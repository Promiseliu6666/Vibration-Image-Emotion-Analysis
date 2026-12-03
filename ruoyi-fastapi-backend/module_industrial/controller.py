"""Bearer-authenticated industrial endpoints using platform permission strings."""
from __future__ import annotations
import asyncio
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from module_admin.service.login_service import LoginService
from module_industrial.service import IndustrialError, IndustrialService, service


def permission(name):
    def check(user=Depends(LoginService.get_current_user)):
        if '*:*:*' not in user.permissions and name not in user.permissions:
            raise HTTPException(403, '无此操作权限')
        if not user.user or not user.user.user_id:
            raise HTTPException(401, '请重新登录')
        return user
    return check


read_user = permission('industrial:process:list')
edit_user = permission('industrial:process:edit')
handle_user = permission('industrial:event:handle')
review_user = permission('industrial:event:review')
router = APIRouter(prefix='/industrial', dependencies=[Depends(read_user)])


def get_service():
    return service


def actor(user):
    return {'id': user.user.user_id, 'name': user.user.user_name}


async def call(fn, *args, **kwargs):
    try:
        return {'code': 200, 'data': await asyncio.to_thread(fn, *args, **kwargs)}
    except IndustrialError as exc:
        raise HTTPException(exc.status_code, exc.message) from exc


class StrictBody(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class ProcessBody(StrictBody):
    code: str = Field(min_length=1, max_length=40)
    unit: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=80)
    station: str = Field(min_length=1, max_length=80)
    equipment: str = Field(default='', max_length=200)
    owner: str = Field(min_length=1, max_length=80)
    route: Literal['undetermined', 'wet_acid', 'phosphate_fertilizer', 'yellow_phosphorus', 'other'] = 'undetermined'
    enabled: bool = True
    sop: str = Field(default='', max_length=200)
    notes: str = Field(default='', max_length=2000)
    version: int | None = Field(default=None, ge=1)


class BindingBody(StrictBody):
    camera_id: str = Field(min_length=1, max_length=100)


class EventBody(StrictBody):
    process_id: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=160)
    description: str = Field(min_length=1, max_length=4000)
    severity: Literal['info', 'warning', 'critical'] = 'warning'
    camera_id: str | None = Field(default=None, max_length=100)


class ImportBody(StrictBody):
    process_id: int = Field(gt=0)
    alarm_id: int = Field(gt=0)


class ActionBody(StrictBody):
    action: Literal['claim', 'resolve', 'close', 'return']
    version: int = Field(ge=1)
    note: str = Field(min_length=1, max_length=2000)


async def get_cameras():
    # Imports stay lazy so service/API tests never initialize video devices.
    from hik_vision.hik_vision import camera_catalog
    from config.database import AsyncSessionLocal
    from module_xuzhou.entity.do.video_do import XuzhouVideo
    from sqlalchemy import select
    catalog = await camera_catalog()
    cameras = catalog['cameras']
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(select(XuzhouVideo).order_by(XuzhouVideo.vid_id))).scalars().all()
        cameras.extend({'camera_id': f'video:{r.vid_id}', 'name': r.vid_name or f'视频设备 {r.vid_id}',
                        'source': 'registered', 'online': None, 'configured': bool(r.vid_uri),
                        'detail': '视频管理设备，在线状态未核验'} for r in rows)
    return {'cameras': cameras, 'notice': catalog.get('xiaozhi_error', '')}


async def get_alarm(alarm_id):
    from config.database import AsyncSessionLocal
    from module_xuzhou.entity.do.alarm_do import XuzhouAlarm
    async with AsyncSessionLocal() as db:
        row = await db.get(XuzhouAlarm, alarm_id)
        if row is None:
            raise HTTPException(404, '原始告警不存在')
        return {'alarm_id': row.alarm_id, 'vid_id': row.vid_id, 'vid_name': row.vid_name,
                'alarm_code': row.alarm_code, 'alarm_time': row.alarm_time.isoformat() if row.alarm_time else None,
                'alarm_content': row.alarm_content}


@router.get('/processes')
async def processes(store: IndustrialService = Depends(get_service)):
    return await call(store.list_processes)


@router.post('/processes')
async def create_process(body: ProcessBody, user=Depends(edit_user), store=Depends(get_service)):
    return await call(store.save_process, body.model_dump(), actor(user))


@router.put('/processes/{process_id}')
async def update_process(process_id: int, body: ProcessBody, user=Depends(edit_user), store=Depends(get_service)):
    if body.version is None:
        raise HTTPException(400, '更新须携带记录版本')
    return await call(store.save_process, body.model_dump(), actor(user), process_id)


@router.get('/cameras')
async def cameras():
    return {'code': 200, 'data': await get_cameras()}


@router.get('/bindings')
async def bindings(store=Depends(get_service)):
    return await call(store.list_bindings)


@router.put('/processes/{process_id}/binding')
async def bind(process_id: int, body: BindingBody, user=Depends(edit_user), store=Depends(get_service)):
    catalog = await get_cameras()
    camera = next((c for c in catalog['cameras'] if c['camera_id'] == body.camera_id), None)
    if camera is None:
        raise HTTPException(404, '摄像头未登记或当前不可用，请刷新设备列表')
    return await call(store.bind_camera, process_id, body.camera_id, camera['name'], actor(user))


@router.delete('/processes/{process_id}/binding')
async def unbind(process_id: int, camera_id: str = Query(max_length=100), user=Depends(edit_user), store=Depends(get_service)):
    return await call(store.unbind_camera, process_id, camera_id, actor(user))


@router.get('/events')
async def events(process_id: int | None = Query(default=None, gt=0), status: str | None = None,
                 page: int = Query(default=1, ge=1), page_size: int = Query(default=20, ge=1, le=100), store=Depends(get_service)):
    return await call(store.list_events, process_id, status, page, page_size)


@router.post('/events')
async def create_event(body: EventBody, user=Depends(handle_user), store=Depends(get_service)):
    return await call(store.create_event, body.model_dump(), actor(user))


@router.post('/events/import-alarm')
async def import_alarm(body: ImportBody, user=Depends(handle_user), store=Depends(get_service)):
    original = await get_alarm(body.alarm_id)
    if not original['vid_id']:
        raise HTTPException(409, '原始告警缺少视频设备关联')
    data = {'process_id': body.process_id, 'camera_id': f"video:{original['vid_id']}",
            'title': f"视频告警 {original['alarm_code'] or '未分类'}",
            'description': f"来自视频设备 {original['vid_name'] or original['vid_id']}，原始告警 #{body.alarm_id}。请核实原始信息并处置。",
            'severity': 'warning'}
    return await call(store.create_event, data, actor(user), 'video_alarm', f'alarm:{body.alarm_id}', original)


@router.get('/events/{event_id}')
async def event_detail(event_id: int, store=Depends(get_service)):
    return await call(store.get_event, event_id)


@router.post('/events/{event_id}/action')
async def event_action(event_id: int, body: ActionBody, user=Depends(LoginService.get_current_user), store=Depends(get_service)):
    required = review_user if body.action in ('close', 'return') else handle_user
    required(user)
    return await call(store.act, event_id, body.action, body.version, body.note, actor(user))
