"""Knowledge administration and retrieval diagnostics for the physical voice tool."""
from __future__ import annotations
import asyncio
import os
import re
from pathlib import Path, PurePosixPath
from typing import Literal
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from module_admin.service.login_service import LoginService
from module_knowledge.ingestion import MAX_UPLOAD_BYTES, extract_sections
from module_knowledge.service import KnowledgeError, KnowledgeService


def permission(*names):
    def check(user=Depends(LoginService.get_current_user)):
        if not user.user or not user.user.user_id:
            raise HTTPException(401, '请重新登录')
        if '*:*:*' not in user.permissions and not any(name in user.permissions for name in names):
            raise HTTPException(403, '无此知识库操作权限')
        return user
    return check


catalog_user = permission('knowledge:ask', 'knowledge:manage')
ask_user = permission('knowledge:ask')
manage_user = permission('knowledge:manage')
router = APIRouter(prefix='/knowledge', dependencies=[Depends(catalog_user)])
def resolve_database_path(raw):
    if not raw:
        return None
    if re.match(r'^[A-Za-z]:[^\\/]', raw) or '\x00' in raw:
        raise ValueError('KNOWLEDGE_DB_PATH must use an absolute or project-relative path')
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = Path(__file__).resolve().parents[2] / path
    return path.resolve()


_default_service = KnowledgeService(resolve_database_path(os.getenv('KNOWLEDGE_DB_PATH')))


def get_service():
    return _default_service


def actor(user):
    return {'id': user.user.user_id, 'name': user.user.user_name}


async def call(fn, *args):
    try:
        return {'code': 200, 'data': await asyncio.to_thread(fn, *args)}
    except KnowledgeError as exc:
        raise HTTPException(exc.status_code, exc.message) from exc


class AskBody(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=2000)
    scope: str = Field(default='通用', min_length=1, max_length=120)


class ActionBody(BaseModel):
    model_config = ConfigDict(extra='forbid')
    action: Literal['publish', 'retire']
    version: int = Field(ge=1)


def query_knowledge(store, question, scope):
    sources = store.search(question, scope, limit=5)
    if not sources:
        return {'mode': 'insufficient', 'answer': '已发布知识资料中未找到足够依据。请补充设备位号、工序或规程名称，或由维护人员补充资料。', 'sources': [],
                'notice': '本页面用于检索验证，不推测现场工艺参数。'}
    if not store.sources_current([s['chunk_id'] for s in sources]):
        return {'mode': 'insufficient', 'answer': '资料版本已更新或停用，请重新检索。', 'sources': []}
    excerpts = [f"{index}. {source['title']}（{source['revision']}，{source['location']}）\n{source['text']}" for index, source in enumerate(sources[:2], 1)]
    return {'mode': 'extractive', 'answer': '检索到以下已发布原文：\n\n' + '\n\n'.join(excerpts), 'sources': sources,
            'notice': '这是知识检索验证结果。实体小智通过 MCP 调用同一资料库，由原有语音对话服务组织回答与播报。'}


@router.get('/catalog')
async def catalog(user=Depends(catalog_user), store=Depends(get_service)):
    result = await call(store.list_documents)
    can_manage = '*:*:*' in user.permissions or 'knowledge:manage' in user.permissions
    scopes = sorted({r['scope'] for r in result['data'] if can_manage or r['state'] == 'published'})
    return {'code': 200, 'data': {'scopes': sorted(set(scopes) | {'通用'}),
            'formats': ['.txt', '.md', '.pdf', '.docx'], 'max_upload_bytes': MAX_UPLOAD_BYTES,
            'model_enabled': False, 'model_configured': False, 'voice_transport': 'mcp', 'device_connected': None}}


@router.get('/documents')
async def documents(user=Depends(manage_user), store=Depends(get_service)):
    return await call(store.list_documents)


@router.get('/documents/{document_id}')
async def document(document_id: int, user=Depends(manage_user), store=Depends(get_service)):
    return await call(store.get_document, document_id)


@router.post('/documents')
async def upload(title: str = Form(min_length=1, max_length=160), doc_key: str = Form(min_length=1, max_length=80),
                 revision: str = Form(min_length=1, max_length=40), scope: str = Form(default='通用', min_length=1, max_length=120),
                 file: UploadFile = File(), user=Depends(manage_user), store=Depends(get_service)):
    try:
        content = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(content) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, '文件超过10 MiB，请拆分后上传')
        filename = PurePosixPath((file.filename or '').replace('\\', '/')).name
        try:
            sections = await asyncio.to_thread(extract_sections, filename, content)
        except KnowledgeError as exc:
            raise HTTPException(exc.status_code, exc.message) from exc
        metadata = dict(title=title, doc_key=doc_key, revision=revision, scope=scope, filename=filename)
        return await call(store.create_document, metadata, sections, actor(user))
    finally:
        await file.close()


@router.post('/documents/{document_id}/action')
async def document_action(document_id: int, body: ActionBody, user=Depends(manage_user), store=Depends(get_service)):
    return await call(store.transition, document_id, body.action, body.version, actor(user))


@router.post('/ask')
async def ask(body: AskBody, user=Depends(ask_user), store=Depends(get_service)):
    return await call(query_knowledge, store, body.question, body.scope)
