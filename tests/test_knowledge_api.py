"""HTTP integration using real routes, isolated sessions and synthetic documents."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
from unittest.mock import patch
import sys
import unittest
from fastapi import FastAPI, Header, HTTPException
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'ruoyi-fastapi-backend'))
from module_knowledge.service import KnowledgeService
from module_knowledge.upload_limit import KnowledgeUploadLimitMiddleware


class KnowledgeApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        module = ModuleType('module_admin.service.login_service')
        class Login:
            @staticmethod
            def get_current_user(authorization: str = Header(default='')):
                name = authorization.removeprefix('Bearer ')
                permissions = {'reader':['knowledge:ask'], 'manager':['knowledge:manage'], 'admin':['*:*:*'], 'none':[]}
                if name not in permissions: raise HTTPException(401, '请登录')
                return SimpleNamespace(permissions=permissions[name], user=SimpleNamespace(user_id=1,user_name=name))
        module.LoginService = Login
        with patch.dict(sys.modules, {'module_admin.service.login_service': module}):
            from module_knowledge import controller
        cls.controller = controller

    def setUp(self):
        self.temp = TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.store = KnowledgeService(Path(self.temp.name)/'knowledge.sqlite3')
        app = FastAPI(); app.include_router(self.controller.router)
        app.add_middleware(KnowledgeUploadLimitMiddleware)
        app.dependency_overrides[self.controller.get_service] = lambda: self.store
        self.client = TestClient(app); self.addCleanup(self.client.close)

    def request(self, method, path, user='admin', **kwargs):
        return self.client.request(method, '/knowledge'+path, headers={'Authorization':f'Bearer {user}'} if user else {}, **kwargs)

    def upload(self, user='manager', revision='R1', scope='通用', text='F-101过滤器堵塞时，应记录差压并通知当班负责人核查。', **extra):
        return self.request('POST','/documents',user, data={'title':'测试过滤器规程','doc_key':'TEST-FILTER','revision':revision,'scope':scope,**extra}, files={'file':('C:\\fakepath\\test.txt',text.encode('utf-8'),'text/plain')})

    def publish(self, key=1):
        result = self.request('POST',f'/documents/{key}/action','manager',json={'action':'publish','version':1})
        self.assertEqual(result.status_code,200,result.text)
        return result

    def test_roles_cannot_bypass_login_or_mix_management_and_question_rights(self):
        self.assertEqual(self.request('GET','/catalog',None).status_code,401)
        self.assertEqual(self.request('GET','/catalog','none').status_code,403)
        self.assertEqual(self.request('GET','/documents','reader').status_code,403)
        self.assertEqual(self.upload('reader').status_code,403)
        self.assertEqual(self.request('POST','/ask','manager',json={'question':'过滤器堵塞'}).status_code,403)
        self.assertEqual(self.request('GET','/catalog','manager').status_code,200)

    def test_upload_is_always_draft_and_filename_is_sanitized(self):
        result = self.upload(state='published',actor_id='99')
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(result.json()['data']['state'],'draft')
        detail = self.request('GET','/documents/1','manager').json()['data']
        self.assertEqual(detail['filename'],'test.txt')
        self.assertEqual(detail['history'][0]['actor_name'],'manager')
        self.assertTrue(detail['chunks'][0]['location'].startswith('第'))
        before = self.request('POST','/ask','reader',json={'question':'F-101过滤器堵塞'}).json()['data']
        self.assertEqual(before['mode'],'insufficient'); self.assertEqual(before['sources'],[])

    def test_publish_search_sources_then_retire_excludes_old_revision(self):
        self.upload(); self.publish()
        result = self.request('POST','/ask','reader',json={'question':'F-101过滤器堵塞怎么办'})
        self.assertEqual(result.status_code,200,result.text)
        data = result.json()['data']
        self.assertEqual(data['mode'],'extractive')
        self.assertEqual(data['sources'][0]['revision'],'R1')
        self.assertIn('通知当班负责人',data['answer'])
        self.assertEqual(self.request('POST','/documents/1/action','manager',json={'action':'retire','version':1}).status_code,409)
        self.assertEqual(self.request('POST','/documents/1/action','manager',json={'action':'retire','version':2}).status_code,200)
        after = self.request('POST','/ask','reader',json={'question':'过滤器堵塞'}).json()['data']
        self.assertEqual(after['mode'],'insufficient')

    def test_scope_mismatch_and_unknown_equipment_do_not_produce_an_answer(self):
        self.upload(scope='测试装置A'); self.publish()
        for body in [{'question':'过滤器堵塞','scope':'测试装置B'}, {'question':'F-999过滤器堵塞','scope':'测试装置A'}]:
            data = self.request('POST','/ask','reader',json=body).json()['data']
            self.assertEqual(data['mode'],'insufficient')
        found = self.request('POST','/ask','reader',json={'question':'F-101过滤器堵塞','scope':'测试装置A'}).json()['data']
        self.assertTrue(found['sources'])

    def test_new_revision_replaces_only_matching_document_scope(self):
        self.upload(); self.publish()
        self.upload(revision='R2',text='F-101过滤器堵塞时，先记录设备编号，再通知现场负责人核查。'); self.publish(2)
        data = self.request('POST','/ask','reader',json={'question':'F-101过滤器堵塞'}).json()['data']
        self.assertEqual({s['revision'] for s in data['sources']},{'R2'})
        self.assertEqual(self.request('GET','/documents/1','manager').json()['data']['state'],'retired')

    def test_unsupported_format_and_empty_or_oversized_upload_fail(self):
        for filename,content,status in [('bad.exe',b'not a document',400),('blank.txt',b'   ',400),('big.txt',b'a'*(10*1024*1024+1),413)]:
            result = self.request('POST','/documents','manager',data={'title':'测试','doc_key':'X','revision':'R1'},files={'file':(filename,content)})
            self.assertEqual(result.status_code,status,result.text)
        self.assertEqual(self.store.list_documents(),[])

    def test_declared_and_streamed_request_size_are_bounded(self):
        self.assertEqual(self.client.post('/knowledge/documents',headers={'Authorization':'Bearer manager','Content-Length':str(12*1024*1024)},content=b'x').status_code,413)
        # No Content-Length: streamed upload is capped before multipart parser.
        boundary = 'kb-test-boundary'
        beginning = f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="test.txt"\r\nContent-Type: text/plain\r\n\r\n'.encode()
        def stream():
            yield beginning
            for _ in range(12): yield b'x'*(1024*1024)
            yield f'\r\n--{boundary}--\r\n'.encode()
        result = self.client.post('/knowledge/documents',headers={'Authorization':'Bearer manager','Content-Type':f'multipart/form-data; boundary={boundary}'},content=stream())
        self.assertEqual(result.status_code,413,result.text)

    def test_upload_cap_applies_with_the_actual_deployment_root_prefix(self):
        app = FastAPI(root_path='/dev-api'); app.include_router(self.controller.router)
        app.add_middleware(KnowledgeUploadLimitMiddleware)
        app.dependency_overrides[self.controller.get_service] = lambda: self.store
        with TestClient(app) as client:
            result = client.post('/dev-api/knowledge/documents',headers={'Authorization':'Bearer manager','Content-Length':str(12*1024*1024)},content=b'x')
            self.assertEqual(result.status_code,413,result.text)
            boundary = 'prefixed-knowledge'
            def stream():
                yield f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="test.txt"\r\n\r\n'.encode()
                for _ in range(12): yield b'x'*(1024*1024)
                yield f'\r\n--{boundary}--\r\n'.encode()
            result = client.post('/dev-api/knowledge/documents',headers={'Authorization':'Bearer manager','Content-Type':f'multipart/form-data; boundary={boundary}'},content=stream())
            self.assertEqual(result.status_code,413,result.text)
            # A valid prefixed upload must still route to the actual endpoint.
            result = client.post('/dev-api/knowledge/documents',headers={'Authorization':'Bearer manager'},data={'title':'测试','doc_key':'PREFIX','revision':'R1'},files={'file':('test.txt','过滤器巡检记录'.encode('utf-8'))})
            self.assertEqual(result.status_code,200,result.text)

    def test_database_override_matches_mcp_path_semantics(self):
        resolve = self.controller.resolve_database_path
        self.assertEqual(resolve('~/knowledge.sqlite3'),(Path('~').expanduser()/'knowledge.sqlite3').resolve())
        self.assertEqual(resolve('.runtime/custom.sqlite3'),(ROOT/'.runtime/custom.sqlite3').resolve())
        with self.assertRaises(ValueError): resolve('C:knowledge.sqlite3')
    def test_request_body_cannot_override_source_or_query_size(self):
        self.assertEqual(self.request('POST','/ask','reader',json={'question':'过滤器','source':'unpublished'}).status_code,422)
        self.assertEqual(self.request('POST','/ask','reader',json={'question':' '*3}).status_code,422)
        self.assertEqual(self.request('POST','/ask','reader',json={'question':'字'*2001}).status_code,422)


if __name__ == '__main__': unittest.main(verbosity=2)
