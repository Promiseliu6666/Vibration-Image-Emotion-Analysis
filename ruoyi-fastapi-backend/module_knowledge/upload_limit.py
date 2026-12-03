"""Bound both declared and streamed multipart body size before file parsing."""
from fastapi import HTTPException
from starlette.responses import JSONResponse
from module_knowledge.ingestion import MAX_UPLOAD_BYTES


class KnowledgeUploadLimitMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get('path', '')
        root = scope.get('root_path', '').rstrip('/')
        if root and (path == root or path.startswith(root + '/')):
            path = path[len(root):] or '/'
        if scope['type'] != 'http' or scope.get('method') != 'POST' or path.rstrip('/') != '/knowledge/documents':
            return await self.app(scope, receive, send)
        limit = MAX_UPLOAD_BYTES + 65536
        headers = dict(scope.get('headers', []))
        try:
            declared = int(headers.get(b'content-length', b'0'))
        except ValueError:
            return await JSONResponse({'detail': '上传请求长度无效'}, status_code=400)(scope, receive, send)
        if declared > limit:
            return await JSONResponse({'detail': '上传请求超过允许大小，单个文件不能超过10 MiB'}, status_code=413)(scope, receive, send)
        consumed = 0
        async def limited_receive():
            nonlocal consumed
            message = await receive()
            if message['type'] == 'http.request':
                consumed += len(message.get('body', b''))
                if consumed > limit:
                    raise HTTPException(413, '上传请求超过允许大小，单个文件不能超过10 MiB')
            return message
        await self.app(scope, limited_receive, send)
