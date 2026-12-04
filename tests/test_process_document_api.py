"""Real document-generation routes with temporary stores and isolated login."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
from unittest.mock import patch
import sys
import unittest
from fastapi import FastAPI, Header, HTTPException
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'ruoyi-fastapi-backend'))
from module_industrial.service import IndustrialService
from module_knowledge.service import KnowledgeService


class ProcessDocumentApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        module = ModuleType('module_admin.service.login_service')
        class Login:
            @staticmethod
            def get_current_user(authorization: str = Header(default='')):
                name = authorization.removeprefix('Bearer ')
                permissions = {
                    'admin': ['*:*:*'],
                    'editor': ['industrial:process:list', 'industrial:process:edit', 'knowledge:manage'],
                    'reader': ['industrial:process:list', 'knowledge:manage'],
                    'operator': ['industrial:process:list', 'industrial:process:edit'],
                    'librarian': ['knowledge:manage'], 'none': [],
                }
                if name not in permissions:
                    raise HTTPException(401, '请登录')
                return SimpleNamespace(permissions=permissions[name], user=SimpleNamespace(user_id=8, user_name=name))
        module.LoginService = Login
        with patch.dict(sys.modules, {'module_admin.service.login_service': module}):
            from module_process_document import controller
            from module_industrial import controller as industrial
            from module_knowledge import controller as knowledge
        cls.controller, cls.industrial, cls.knowledge = controller, industrial, knowledge

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.env = patch.dict('os.environ', {'PROCESS_DOC_BASE_URL': '', 'PROCESS_DOC_API_KEY': '', 'PROCESS_DOC_MODEL': ''})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.industrial_store = IndustrialService(Path(self.temp.name) / 'industrial.sqlite3')
        self.knowledge_store = KnowledgeService(Path(self.temp.name) / 'knowledge.sqlite3')
        self.actor = {'id': 8, 'name': 'editor'}
        self.process = self.industrial_store.save_process(dict(code='TEST-01', unit='测试装置', name='过滤',
            station='巡检点', equipment='F-101', owner='测试岗位', route='undetermined', enabled=True, sop='', notes=''), self.actor)
        source = self.knowledge_store.create_document(dict(doc_key='TEST-SOURCE', revision='R1', title='F-101过滤规程', scope='测试装置'),
            [{'location': '第2节', 'text': 'F-101过滤巡检须记录设备标识和差压，异常时通知当班负责人核查。'}], self.actor)
        self.source = self.knowledge_store.transition(source['id'], 'publish', source['version'], self.actor)
        app = FastAPI()
        app.include_router(self.controller.router)
        app.dependency_overrides[self.industrial.get_service] = lambda: self.industrial_store
        app.dependency_overrides[self.knowledge.get_service] = lambda: self.knowledge_store
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def request(self, method, path='', user='editor', **kwargs):
        return self.client.request(method, '/industrial/process-documents' + path,
            headers={'Authorization': f'Bearer {user}'} if user else {}, **kwargs)

    def create(self, **updates):
        return self.request('POST', json={'process_id': self.process['id'], 'scope': '测试装置', 'document_type': 'sop', **updates})

    def test_permissions_apply_to_every_operation(self):
        for user, status in [(None, 401), ('none', 403), ('operator', 403), ('librarian', 403), ('reader', 200)]:
            for path in ('', '/config'):
                self.assertEqual(self.request('GET', path, user).status_code, status)
        job = self.create().json()['data']
        self.assertEqual(self.request('GET', f'/{job["id"]}', 'reader').status_code, 200)
        for path, body in [('', {'process_id': self.process['id'], 'scope': '测试装置', 'document_type': 'sop'}),
            (f'/{job["id"]}/generate', {'version': job['version'], 'outline': job['outline']}),
            (f'/{job["id"]}/save', {'version': job['version'], 'title': '测试', 'doc_key': 'X', 'revision': 'R1', 'content': '正文'})]:
            self.assertEqual(self.request('POST', path, 'reader', json=body).status_code, 403)

    def test_full_workflow_preserves_sources_and_saves_only_a_draft(self):
        result = self.create()
        self.assertEqual(result.status_code, 200, result.text)
        job = result.json()['data']
        self.assertEqual(job['status'], 'outline_review')
        self.assertEqual(job['process_snapshot']['code'], 'TEST-01')
        self.assertTrue(job['sources'])
        self.assertEqual(job['sources'][0]['revision'], 'R1')
        generated = self.request('POST', f'/{job["id"]}/generate', json={'version': job['version'], 'outline': job['outline']})
        self.assertEqual(generated.status_code, 200, generated.text)
        ready = generated.json()['data']
        self.assertEqual(ready['status'], 'draft_ready')
        body = dict(version=ready['version'], title='过滤操作规程草稿', doc_key='GENERATED-TEST', revision='D1', content=ready['content'] + '\n人工核对记录。')
        saved = self.request('POST', f'/{job["id"]}/save', json=body)
        self.assertEqual(saved.status_code, 200, saved.text)
        detail = saved.json()['data']
        self.assertEqual(detail['status'], 'saved')
        document = self.knowledge_store.get_document(detail['knowledge_document_id'])
        self.assertEqual(document['state'], 'draft')
        self.assertIn('人工核对记录', '\n'.join(s['text'] for s in document['sections']))
        self.assertEqual(self.request('GET', f'/{job["id"]}').json()['data']['knowledge_document_id'], document['id'])
        self.assertEqual(len(self.request('GET', f'?process_id={self.process["id"]}').json()['data']), 1)
        self.assertEqual(self.industrial_store.list_processes()[0]['sop'], '')

    def test_server_rejects_extra_fields_stale_version_and_stale_sources(self):
        self.assertEqual(self.create(sources=[]).status_code, 422)
        self.assertEqual(self.create(document_type='unknown').status_code, 422)
        self.assertEqual(self.create(process_id=999).status_code, 404)
        job = self.create().json()['data']
        self.assertEqual(self.request('POST', f'/{job["id"]}/generate', json={'version': job['version'] + 1, 'outline': job['outline']}).status_code, 409)
        self.assertEqual(self.request('POST', f'/{job["id"]}/generate', json={'version': job['version'], 'outline': []}).status_code, 422)
        self.knowledge_store.transition(self.source['id'], 'retire', self.source['version'], self.actor)
        result = self.request('POST', f'/{job["id"]}/generate', json={'version': job['version'], 'outline': job['outline']})
        self.assertEqual(result.status_code, 409, result.text)

    def test_config_never_exposes_credentials_or_calls_external_services(self):
        with patch.dict('os.environ', {'PROCESS_DOC_BASE_URL': 'https://example.invalid/v1', 'PROCESS_DOC_API_KEY': 'TEST-PRIVATE-SENTINEL', 'PROCESS_DOC_MODEL': 'test-model'}):
            result = self.request('GET', '/config')
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(result.json()['data']['mode'], 'model')
            self.assertNotIn('TEST-PRIVATE-SENTINEL', result.text)
            self.assertNotIn('example.invalid', result.text)


if __name__ == '__main__':
    unittest.main(verbosity=2)
