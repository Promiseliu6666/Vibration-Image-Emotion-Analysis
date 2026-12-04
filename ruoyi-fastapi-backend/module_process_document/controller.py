"""Process-document drafts under the platform's existing user permissions."""
from __future__ import annotations

import asyncio
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from module_industrial import controller as industrial_controller
from module_industrial.service import IndustrialError
from module_knowledge import controller as knowledge_controller
from module_knowledge.service import KnowledgeError
from module_process_document.service import ProcessDocumentService


router = APIRouter(prefix='/industrial/process-documents',
                   dependencies=[Depends(industrial_controller.read_user), Depends(knowledge_controller.manage_user)])


def get_service(industrial=Depends(industrial_controller.get_service), knowledge=Depends(knowledge_controller.get_service)):
    return ProcessDocumentService(knowledge, industrial)


async def call(fn, *args):
    try:
        return {'code': 200, 'data': await asyncio.to_thread(fn, *args)}
    except (KnowledgeError, IndustrialError) as exc:
        raise HTTPException(exc.status_code, exc.message) from exc


class StrictBody(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class CreateBody(StrictBody):
    process_id: int = Field(gt=0)
    scope: str = Field(min_length=1, max_length=120)
    document_type: Literal['sop', 'inspection', 'training'] = 'sop'


class GenerateBody(StrictBody):
    version: int = Field(ge=1)
    outline: list[str] = Field(min_length=1, max_length=12)


class SaveBody(StrictBody):
    version: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=160)
    doc_key: str = Field(min_length=1, max_length=80)
    revision: str = Field(min_length=1, max_length=40)
    content: str = Field(min_length=1, max_length=100_000)


@router.get('/config')
async def config(store=Depends(get_service)):
    return {'code': 200, 'data': store.config()}


@router.get('')
async def jobs(process_id: int | None = Query(default=None, gt=0), store=Depends(get_service)):
    return await call(store.list_jobs, process_id)


@router.post('')
async def create(body: CreateBody, user=Depends(industrial_controller.edit_user), store=Depends(get_service)):
    return await call(store.create_job, body.process_id, body.scope, body.document_type, industrial_controller.actor(user))


@router.get('/{run_id}')
async def detail(run_id: int, store=Depends(get_service)):
    return await call(store.get_job, run_id)


@router.post('/{run_id}/generate')
async def generate(run_id: int, body: GenerateBody, user=Depends(industrial_controller.edit_user), store=Depends(get_service)):
    return await call(store.generate, run_id, body.version, body.outline, industrial_controller.actor(user))


@router.post('/{run_id}/save')
async def save(run_id: int, body: SaveBody, user=Depends(industrial_controller.edit_user), store=Depends(get_service)):
    return await call(store.save, run_id, body.version, body.title, body.doc_key, body.revision, body.content,
                      industrial_controller.actor(user))
