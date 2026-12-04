import ast
import asyncio
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'ruoyi-fastapi-backend'))
from hik_vision.monitor_runtime import MonitorRuntime


async def test_one_background_job_survives_preview_exit_until_stop():
    runtime = MonitorRuntime()
    entered, done = asyncio.Event(), asyncio.Event()
    calls = []

    async def run():
        calls.append(1)
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            done.set()

    assert runtime.ensure('local', run)
    await entered.wait()
    assert runtime.ensure('local', run)
    await asyncio.sleep(0)
    assert calls == [1] and not done.is_set()
    runtime.publish('local', b'first')
    runtime.publish('local', b'latest')
    assert runtime.frames['local'] == (2, b'latest')
    await runtime.stop()
    assert done.is_set() and not runtime.tasks and not runtime.frames
    assert not runtime.ensure('local', run)
    runtime.publish('local', b'late')
    assert not runtime.frames


async def test_failed_background_job_can_be_restarted():
    runtime = MonitorRuntime()
    async def fail():
        raise RuntimeError('camera disconnected')
    runtime.ensure('local', fail)
    await asyncio.sleep(0)
    assert 'local' in runtime.errors
    runtime.ensure('local', fail)
    assert 'local' not in runtime.errors
    await runtime.stop()


def test_camera_hub_releases_native_handle_and_blocks_stale_readers():
    from hik_vision.camera_hub import CameraHub
    opened, released = [], []
    ready = threading.Event()
    class Capture:
        def get(self, prop): return 10
        def read(self):
            ready.set()
            return False, None
        def release(self): released.append(1)
    def open_capture(source):
        opened.append(source)
        return Capture()
    hub = CameraHub('local', open_capture)
    reader = hub.subscribe()
    assert ready.wait(2)
    assert hub.close()
    count = len(opened)
    reader.read()
    hub.latest()
    assert len(opened) == count and released
    ready.clear()
    hub.resume()
    hub.touch()
    assert ready.wait(2)
    assert len(opened) > count
    assert hub.close()


def test_fatigue_close_does_not_allow_stale_feed_to_restart_models():
    source = (ROOT / 'fatigue_model_bundle/platform_service.py').read_text(encoding='utf-8-sig')
    tree = ast.parse(source)
    node = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'SessionManager')
    namespace = {'threading': threading, 'SESSION_IDLE_SECONDS': 60, '_validate_camera_args': lambda *args: None}
    exec(compile('from __future__ import annotations\n' + ast.unparse(node), '<session-manager>', 'exec'), namespace)
    manager = namespace['SessionManager']('bridge', 'secret')
    session = SimpleNamespace(stop=lambda: None, is_alive=lambda: False)
    manager._session = session
    manager.close()
    with pytest.raises(ValueError, match='已关闭'):
        manager.results('local')
    with pytest.raises(ValueError, match='已关闭'):
        manager.frame_snapshot('local')
    with pytest.raises(ValueError, match='已关闭'):
        manager.reset('local')
    manager.resume()
    assert not manager._suspended


def controller_functions(names, namespace):
    tree = ast.parse((ROOT / 'ruoyi-fastapi-backend/hik_vision/hik_vision.py').read_text(encoding='utf-8-sig'))
    functions = [node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names]
    for node in functions:
        node.decorator_list = []
    exec(compile(ast.fix_missing_locations(ast.Module(body=functions, type_ignores=[])), '<monitor-controller>', 'exec'), namespace)
    return namespace


async def test_stop_all_closes_every_source_even_when_one_service_fails():
    runtime = MonitorRuntime()
    closed, reset = [], []
    class Hub:
        def __init__(self, key): self.key = key
        def close(self): closed.append(self.key); return True
    async def service(name, action):
        assert runtime.stopped
        assert action == 'stop-all'
        return ['小智服务未确认关闭'] if name == 'xiaozhi' else []
    namespace = controller_functions({'monitor_stop_all'}, {
        'monitor_runtime': runtime, 'asyncio': asyncio,
        '_monitor_service_command': service,
        'camera_hubs': {key: Hub(key) for key in ('local', 'rtsp', 'xiaozhi:a')},
        'reset_analysis_state': reset.append,
    })
    result = await namespace['monitor_stop_all']()
    assert result['stopped']
    assert set(closed) == set(reset) == {'local', 'rtsp', 'xiaozhi:a'}
    assert result['warnings'] == ['小智服务未确认关闭']


async def test_stopped_monitor_requires_explicit_resume():
    from fastapi import HTTPException
    runtime = MonitorRuntime()
    await runtime.stop()
    started, resumed = [], []
    async def resolve(*args, **kwargs): return kwargs['camera_id']
    async def service(name, action): resumed.append((name, action)); return []
    namespace = controller_functions({'monitor_start'}, {
        'MonitorStart': object, 'monitor_runtime': runtime, 'asyncio': asyncio,
        'HTTPException': HTTPException, 'resolve_registered_camera_source': resolve,
        '_monitor_service_command': service,
        'camera_hubs': {'local': SimpleNamespace(resume=lambda: None)},
        '_ensure_background_monitor': started.append,
    })
    with pytest.raises(HTTPException) as error:
        await namespace['monitor_start'](SimpleNamespace(camera_id='local', resume=False, background=True))
    assert error.value.status_code == 423 and not started and not resumed
    result = await namespace['monitor_start'](SimpleNamespace(camera_id='local', resume=True, background=True))
    assert not result['stopped'] and started == ['local']
    assert set(resumed) == {('xiaozhi', 'resume'), ('fatigue', 'resume')}
    await namespace['monitor_start'](SimpleNamespace(camera_id='local', resume=False, background=False))
    assert started == ['local'], 'The Xiaozhi page must reuse its existing analyzer'
