"""Raw physical-device frames for the local vibration service; no webcam fallback."""
import hmac
import asyncio
import time
from collections.abc import Mapping
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import Response
from app.core.paths import RUNTIME_DIR
from app.core import live_state
from app.core.db import get_connection

router = APIRouter(prefix='/api/camera-source')
_monitor_lock = asyncio.Lock()
_EXCLUDED_PREFIXES = ('vibration-', 'sim-', 'test-', 'reproduction-', 'e2e-')


def check(request):
    if not request.client or request.client.host not in ('127.0.0.1', '::1'):
        raise HTTPException(403, '仅允许本机摄像头接入')
    key_file = RUNTIME_DIR / 'camera-bridge-secret.txt'
    try:
        expected = key_file.read_text(encoding='utf-8').strip()
    except (OSError, UnicodeError) as exc:
        raise HTTPException(503, '小智摄像头共享配置缺失，请检查本机运行环境') from exc
    if not expected:
        raise HTTPException(503, '小智摄像头共享配置为空，请检查本机运行环境')
    if not hmac.compare_digest(request.headers.get('X-Camera-Bridge-Key', ''), expected):
        raise HTTPException(403, '摄像头接入认证失败')


def physical_device_id(value):
    return (isinstance(value, str) and bool(value) and value == value.strip()
            and len(value) <= 128 and not any(ord(char) < 32 or ord(char) == 127 for char in value)
            and not value.casefold().startswith(_EXCLUDED_PREFIXES))


def devices():
    connection = get_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT device_id,name FROM devices ORDER BY created_at DESC')
            rows = cursor.fetchall()
    finally:
        connection.close()
    result = []
    for row in rows:
        if not isinstance(row, Mapping) or not physical_device_id(row.get('device_id')):
            continue
        device_id = row['device_id']
        state = live_state.status(device_id)
        online = bool(state.get('online')) if isinstance(state, Mapping) else False
        result.append({**row, 'online': online})
    return result


@router.get('/devices')
def list_devices(request: Request):
    check(request)
    return {'devices': devices()}


@router.get('/frame')
def frame(request: Request, device_id: str = ''):
    check(request)
    from app.core import monitoring
    if not monitoring.enabled:
        raise HTTPException(423, '全部摄像头已关闭')
    rows = devices()
    if device_id:
        row = next((item for item in rows if item['device_id'] == device_id), None)
        if row is None:
            raise HTTPException(404, '小智摄像头不存在或不是物理设备')
    else:
        row = next((item for item in rows if item['online']), rows[0] if rows else None)
    if row is None:
        raise HTTPException(503, '尚未连接小智摄像头，请在设备管理中接入')
    state = live_state.status(row['device_id'])
    try:
        stamp = float(state.get('last_received', 0))
    except (ValueError, TypeError, AttributeError):
        stamp = 0
    jpeg = live_state.preview(row['device_id'])
    age = time.time() - stamp
    if not jpeg or stamp <= 0 or age > 5 or age < -5:
        raise HTTPException(503, '小智摄像头暂无新画面，请在小智设备管理中启动采集')
    return Response(jpeg, media_type='image/jpeg', headers={
        'Cache-Control': 'no-store', 'X-Captured-At': str(stamp),
        'X-Frame-Sequence': str(stamp), 'X-Device-Id': row['device_id']})


@router.post('/monitor/stop-all')
async def stop_all(request: Request):
    check(request)
    async with _monitor_lock:
        from app.core import monitoring
        from app.device import capture_control
        from app.api import camera_bridge, console_health, ws_handler
        if monitoring.enabled:
            snapshot = await asyncio.to_thread(capture_control.status)
            monitoring.collectors = [row for row in snapshot.get('collectors', []) if row.get('running')]
        monitoring.stop()
        await camera_bridge.shutdown()
        await asyncio.to_thread(capture_control.set_running, False)
        console_health.invalidate()
        while not ws_handler.frame_queue.empty():
            payload = ws_handler.frame_queue.get_nowait()
            ws_handler.frame_queue.task_done()
            await asyncio.to_thread(ws_handler._discard_frame, payload)
        with live_state._lock:
            live_state._devices.clear()
        return {'stopped': True}


@router.post('/monitor/resume')
async def resume_all(request: Request):
    check(request)
    async with _monitor_lock:
        from app.core import monitoring
        from app.device import capture_control, usb_identity
        from app.api import console_health
        errors = []
        if not monitoring.enabled:
            ports = await asyncio.to_thread(usb_identity.camera_ports)
            monitoring.resume()
            for collector in monitoring.collectors:
                port = next((item for item in ports if item.serial_number == collector.get('usb_serial')), None)
                if port is None:
                    errors.append('原 USB 设备已断开，请重新检测接入')
                    continue
                try:
                    await asyncio.to_thread(capture_control.set_running, True, port=port.device, device_id=collector.get('device_id'))
                except (OSError, ValueError, RuntimeError):
                    errors.append('USB 设备恢复失败，请重新检测接入')
        console_health.invalidate()
        return {'stopped': False, 'errors': errors}
