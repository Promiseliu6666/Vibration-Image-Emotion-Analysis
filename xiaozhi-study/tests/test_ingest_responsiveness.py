"""Regression checks for multi-device ingestion responsiveness."""
import asyncio
import threading
import time
from collections import OrderedDict
from pathlib import Path
from types import SimpleNamespace

import cv2
import httpx
import numpy as np
import pytest
from fastapi import FastAPI, HTTPException

from app.api import ws_handler
from app.core import live_state
from app.core.latest_frames import LatestFrames
from app.device import device_registry


@pytest.fixture
def ingest(monkeypatch, tmp_path):
    from app.core import monitoring
    monkeypatch.setattr(monitoring, 'enabled', True)
    monkeypatch.setattr(monitoring, 'generation', 0)
    monkeypatch.setattr(monitoring, 'collectors', [])
    monkeypatch.setattr(ws_handler, 'FRAME_SAVE_DIR', str(tmp_path))
    monkeypatch.setattr(ws_handler, '_analysis_received', {})
    monkeypatch.setattr(ws_handler, '_analysis_order', {})
    monkeypatch.setattr(ws_handler, '_analysis_pending', set())
    monkeypatch.setattr(ws_handler, '_frame_slots', asyncio.Semaphore(2))
    monkeypatch.setattr(ws_handler, '_known_devices', OrderedDict())
    loop_thread = threading.get_ident()

    class LoopQueue(LatestFrames):
        def put_nowait(self, item):
            assert threading.get_ident() == loop_thread, 'queue used from a worker'
            super().put_nowait(item)

    queue = LoopQueue(10)
    monkeypatch.setattr(ws_handler, 'frame_queue', queue)
    ok, encoded = cv2.imencode('.jpg', np.zeros((48, 64, 3), np.uint8))
    assert ok
    yield encoded.tobytes(), queue, tmp_path
    for device in list(live_state._devices):
        if device.startswith('perf-'):
            live_state.forget(device)


async def test_six_devices_keep_page_responsive_and_bound_preparation(monkeypatch, ingest):
    jpeg, queue, _ = ingest
    prepare = ws_handler._prepare_frame
    started, release = threading.Event(), threading.Event()
    lock = threading.Lock()
    active = peak = 0

    def slow_prepare(*args):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
            if active == 2:
                started.set()
        try:
            assert release.wait(5), 'event loop stalled during frame preparation'
            return prepare(*args)
        finally:
            with lock:
                active -= 1

    monkeypatch.setattr(ws_handler, '_prepare_frame', slow_prepare)
    app = FastAPI()

    @app.get('/page-status')
    async def page_status():
        return {'online': live_state.status('perf-0')['online']}

    tasks = [asyncio.create_task(ws_handler._process_frame(jpeg, f'perf-{i}')) for i in range(6)]
    try:
        assert await asyncio.to_thread(started.wait, 2)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
            response = await asyncio.wait_for(client.get('/page-status'), .5)
        assert response.json() == {'online': True}
        assert not any(task.done() for task in tasks)
    finally:
        release.set()
        results = await asyncio.gather(*tasks)
    assert all(results) and peak == 2 and queue.qsize() == 6
    for _ in range(6):
        frame = await asyncio.wait_for(queue.get(), .5)
        assert Path(frame['filepath']).read_bytes() == jpeg
        queue.task_done()
    await asyncio.wait_for(queue.join(), .5)


@pytest.mark.parametrize('cancel', [False, True])
async def test_slow_sample_keeps_latest_preview_and_cleans_on_cancel(monkeypatch, ingest, cancel):
    jpeg, queue, directory = ingest
    prepare = ws_handler._prepare_frame
    started, release = threading.Event(), threading.Event()

    def slow_prepare(*args):
        started.set()
        assert release.wait(5)
        return prepare(*args)

    monkeypatch.setattr(ws_handler, '_prepare_frame', slow_prepare)
    task = asyncio.create_task(ws_handler._process_frame(jpeg, 'perf-preview'))
    try:
        assert await asyncio.to_thread(started.wait, 2)
        newer = jpeg + b'new-frame'
        assert await asyncio.wait_for(ws_handler._process_frame(newer, 'perf-preview'), .5)
        assert live_state.preview('perf-preview') == newer
        if cancel:
            task.cancel()
            await asyncio.sleep(0)
    finally:
        release.set()
        if cancel:
            with pytest.raises(asyncio.CancelledError):
                await task
        else:
            assert await task
    assert live_state.preview('perf-preview') == newer
    assert not ws_handler._analysis_pending
    assert queue.qsize() == (0 if cancel else 1)
    assert len(list(directory.rglob('*.jpg'))) == (0 if cancel else 1)


async def test_queue_full_cleans_file_and_allows_retry(monkeypatch, ingest):
    jpeg, _, directory = ingest
    queue = LatestFrames(1)
    monkeypatch.setattr(ws_handler, 'frame_queue', queue)
    queue.put_nowait({'device_id': 'other', 'filepath': ''})
    assert not await ws_handler._process_frame(jpeg, 'perf-full')
    assert not list(directory.rglob('*.jpg'))
    assert not ws_handler._analysis_pending and not ws_handler._analysis_received
    queue.get_nowait()
    queue.task_done()
    assert await ws_handler._process_frame(jpeg, 'perf-full')


async def test_close_all_drains_frames_stops_collectors_and_requires_resume(monkeypatch, ingest):
    from app.api import camera_source, camera_bridge
    from app.core import monitoring
    from app.device import capture_control, usb_identity
    jpeg, queue, directory = ingest
    calls = []
    monkeypatch.setattr(camera_source, 'check', lambda request: calls.append('authenticated'))
    monkeypatch.setattr(capture_control, 'status', lambda: {'collectors': [
        {'running': True, 'usb_serial': 'physical-serial', 'device_id': 'perf-usb', 'port': 'COM5'}]})
    monkeypatch.setattr(capture_control, 'set_running', lambda enabled, **kwargs: calls.append((enabled, kwargs)))
    monkeypatch.setattr(usb_identity, 'camera_ports', lambda: [SimpleNamespace(serial_number='physical-serial', device='COM8')])
    async def shutdown(): calls.append('bridges-stopped')
    monkeypatch.setattr(camera_bridge, 'shutdown', shutdown)
    assert await ws_handler._process_frame(jpeg, 'perf-usb')
    assert queue.qsize() == 1
    assert (await camera_source.stop_all(None))['stopped']
    assert not monitoring.enabled
    assert queue.empty() and not list(directory.rglob('*.jpg'))
    await asyncio.wait_for(queue.join(), .5)
    assert not await ws_handler._process_frame(jpeg, 'perf-late')
    assert not live_state.status('perf-usb')['online']
    assert (False, {}) in calls
    assert not (await camera_source.resume_all(None))['stopped']
    assert (True, {'port': 'COM8', 'device_id': 'perf-usb'}) in calls
    assert monitoring.enabled


async def test_stop_while_decoding_cannot_publish_a_late_frame(monkeypatch, ingest):
    from app.core import monitoring
    jpeg, queue, directory = ingest
    prepare = ws_handler._prepare_frame
    started, release = threading.Event(), threading.Event()
    def slow_prepare(*args):
        started.set()
        assert release.wait(5)
        return prepare(*args)
    monkeypatch.setattr(ws_handler, '_prepare_frame', slow_prepare)
    task = asyncio.create_task(ws_handler._process_frame(jpeg, 'perf-stop'))
    try:
        assert await asyncio.to_thread(started.wait, 2)
        monitoring.stop()
    finally:
        release.set()
        assert not await task
    assert queue.empty() and not list(directory.rglob('*.jpg'))


async def test_older_explicit_request_cannot_replace_newer_frame(monkeypatch, ingest):
    jpeg, queue, directory = ingest
    prepare = ws_handler._prepare_frame
    started, release = threading.Event(), threading.Event()

    def reordered_prepare(*args):
        if args[5] == 'old-request':
            started.set()
            assert release.wait(5)
        return prepare(*args)

    monkeypatch.setattr(ws_handler, '_prepare_frame', reordered_prepare)
    old = asyncio.create_task(ws_handler._process_frame(jpeg, 'perf-order', request_id='old-request'))
    try:
        assert await asyncio.to_thread(started.wait, 2)
        assert await ws_handler._process_frame(jpeg, 'perf-order', request_id='new-request')
    finally:
        release.set()
        assert not await old
    assert queue.get_nowait()['request_id'] == 'new-request'
    queue.task_done()
    assert len(list(directory.rglob('*.jpg'))) == 1


def test_registration_cache_expires_and_never_bypasses_removal(monkeypatch, ingest):
    clock = [100.]
    blocked = set()
    calls = []
    monkeypatch.setattr(ws_handler, 'time', SimpleNamespace(monotonic=lambda: clock[0]))
    monkeypatch.setattr(device_registry, 'blocked', lambda device: device in blocked)
    monkeypatch.setattr(ws_handler, '_ensure_device_unlocked', lambda device: calls.append(device))
    for _ in range(30):
        ws_handler._ensure_device('perf-cache')
    assert calls == ['perf-cache']
    clock[0] += 5.1
    ws_handler._ensure_device('perf-cache')
    assert len(calls) == 2
    blocked.add('perf-cache')
    with pytest.raises(HTTPException) as error:
        ws_handler._ensure_device('perf-cache')
    assert error.value.status_code == 409
    assert 'perf-cache' not in ws_handler._known_devices


@pytest.mark.parametrize('multipart', [False, True])
async def test_local_http_upload_awaits_processing(monkeypatch, ingest, multipart):
    jpeg, queue, _ = ingest
    loop_thread = threading.get_ident()

    def ensure(device):
        assert threading.get_ident() != loop_thread

    monkeypatch.setattr(ws_handler, '_ensure_device', ensure)
    app = FastAPI()
    app.include_router(ws_handler.router)
    transport = httpx.ASGITransport(app=app, client=('127.0.0.1', 123))
    async with httpx.AsyncClient(transport=transport, base_url='http://test') as client:
        kwargs = {'files': {'file': ('frame.jpg', jpeg, 'image/jpeg')}} if multipart else {'content': jpeg}
        response = await client.post('/upload/frame?device_id=perf-http', **kwargs)
    assert response.json() == {'status': 'ok'}
    assert queue.get_nowait()['preview_jpeg'] == jpeg
    queue.task_done()


async def test_wireless_request_keeps_explicit_analysis_id(monkeypatch, ingest):
    from app.api import network_ingest
    jpeg, queue, _ = ingest
    monkeypatch.setattr(network_ingest, '_times', OrderedDict())

    async def body(request):
        return jpeg

    monkeypatch.setattr(network_ingest, 'jpeg_body', body)
    monkeypatch.setattr(network_ingest.access_control, 'seen', lambda *args: None)
    device = 'perf-wireless'
    ws_handler._analysis_received[device] = time.monotonic()
    request_id = await network_ingest.accept(None, {'device_id': device})
    payload = queue.get_nowait()
    queue.task_done()
    assert payload['request_id'] == request_id
    assert payload['preview_jpeg'] == jpeg


async def test_websocket_registration_and_decode_run_off_loop(monkeypatch, ingest):
    import base64
    import json
    from starlette.websockets import WebSocketDisconnect
    jpeg, queue, _ = ingest
    loop_thread = threading.get_ident()
    decode = ws_handler._decode_upload

    def ensure(device):
        assert threading.get_ident() != loop_thread

    def checked_decode(*args):
        assert threading.get_ident() != loop_thread
        return decode(*args)

    class Socket:
        client = SimpleNamespace(host='127.0.0.1')
        read = False

        def __init__(self):
            self.sent = []

        async def accept(self):
            pass

        async def receive_text(self):
            if self.read:
                raise WebSocketDisconnect()
            self.read = True
            return json.dumps({'image': base64.b64encode(jpeg).decode()})

        async def send_text(self, text):
            self.sent.append(text)

    monkeypatch.setattr(ws_handler, '_ensure_device', ensure)
    monkeypatch.setattr(ws_handler, '_decode_upload', checked_decode)
    ws = Socket()
    await ws_handler.device_websocket(ws, 'perf-ws')
    assert ws.sent == ['{"status": "ok"}']
    assert queue.get_nowait()['device_id'] == 'perf-ws'
    queue.task_done()
