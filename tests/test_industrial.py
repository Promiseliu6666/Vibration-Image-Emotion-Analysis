"""Service invariants and real HTTP routes with isolated login/video dependencies."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, patch
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'ruoyi-fastapi-backend'))
from module_industrial.service import IndustrialService, IndustrialError

ACTOR = {'id': 10, 'name': '操作员'}
REVIEWER = {'id': 20, 'name': '复核员'}


def process_data(code='PA-01'):
    return dict(code=code, unit='试点装置', name='过滤', station='巡检点一', equipment='F-01',
                owner='当班班长', route='undetermined', enabled=True, sop='SOP-01', notes='')


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'industrial.sqlite3'
        self.store = IndustrialService(self.path)
        self.process = self.store.save_process(process_data(), ACTOR)

    def event(self, **updates):
        data = dict(process_id=self.process['id'], title='现场异常', description='人工核实记录', severity='warning')
        data.update(updates)
        return self.store.create_event(data, ACTOR)

    def assert_error(self, status, fn, *args, **kwargs):
        with self.assertRaises(IndustrialError) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.status_code, status)

    def test_process_validation_uniqueness_and_optimistic_lock(self):
        self.assert_error(409, self.store.save_process, process_data(), ACTOR)
        self.assert_error(400, self.store.save_process, process_data('bad code'), ACTOR)
        invalid = process_data('PA-02'); invalid['owner'] = '   '
        self.assert_error(400, self.store.save_process, invalid, ACTOR)
        data = process_data(); data.update(version=1, name='新名称')
        saved = self.store.save_process(data, ACTOR, self.process['id'])
        self.assertEqual(saved['version'], 2)
        self.assert_error(409, self.store.save_process, data, ACTOR, self.process['id'])

    def test_binding_requires_enabled_process_and_cannot_silently_move(self):
        other = self.store.save_process(process_data('PA-02'), ACTOR)
        self.store.bind_camera(self.process['id'], 'local', '本机', ACTOR)
        self.assert_error(409, self.store.bind_camera, other['id'], 'local', '本机', ACTOR)
        self.assert_error(404, self.store.unbind_camera, other['id'], 'local', ACTOR)
        self.store.unbind_camera(self.process['id'], 'local', ACTOR)
        self.store.bind_camera(other['id'], 'local', '本机', ACTOR)
        data = process_data('PA-02'); data.update(version=1, enabled=False)
        self.store.save_process(data, ACTOR, other['id'])
        self.assert_error(409, self.store.bind_camera, other['id'], 'rtsp', 'RTSP', ACTOR)
        self.assert_error(409, self.event, process_id=other['id'])
        self.assertEqual(len(self.store.list_bindings()), 1)

    def test_event_requires_matching_camera_and_preserves_process_snapshot(self):
        self.assert_error(409, self.event, camera_id='local')
        self.store.bind_camera(self.process['id'], 'local', '本机', ACTOR)
        event = self.event(camera_id='local')
        data = process_data(); data.update(version=1, name='改名')
        self.store.save_process(data, ACTOR, self.process['id'])
        self.store.unbind_camera(self.process['id'], 'local', ACTOR)
        saved = self.store.get_event(event['id'])
        self.assertEqual(saved['process_snapshot']['name'], '过滤')
        self.assertEqual(saved['camera_id'], 'local')

    def test_workflow_requires_handler_and_independent_review_with_audit(self):
        event = self.event()
        self.assert_error(409, self.store.act, event['id'], 'close', 1, '跳过处理', REVIEWER)
        event = self.store.act(event['id'], 'claim', 1, '确认现场情况', ACTOR)
        self.assert_error(403, self.store.act, event['id'], 'resolve', 2, '越权处理', REVIEWER)
        event = self.store.act(event['id'], 'resolve', 2, '已处理并提交', ACTOR)
        self.assert_error(403, self.store.act, event['id'], 'close', 3, '自行关闭', ACTOR)
        event = self.store.act(event['id'], 'return', 3, '补充现场情况', REVIEWER)
        event = self.store.act(event['id'], 'resolve', 4, '补充核实记录', ACTOR)
        event = self.store.act(event['id'], 'close', 5, '复核通过', REVIEWER)
        self.assertEqual(event['status'], 'closed')
        self.assertEqual([x['action'] for x in event['history']], ['create', 'claim', 'resolve', 'return', 'resolve', 'close'])
        self.assert_error(409, self.store.act, event['id'], 'claim', 6, '再次认领', ACTOR)

    def test_concurrent_claim_accepts_one_operator_and_one_audit_entry(self):
        event = self.event()
        def claim(index):
            try:
                # Separate service instances exercise SQLite transaction isolation.
                return IndustrialService(self.path).act(event['id'], 'claim', 1, '确认', {'id': index+1, 'name': str(index)})
            except IndustrialError as exc:
                return exc.status_code
        with ThreadPoolExecutor(max_workers=5) as pool:
            results = list(pool.map(claim, range(5)))
        self.assertEqual(sum(isinstance(r, dict) for r in results), 1)
        self.assertEqual(results.count(409), 4)
        self.assertEqual(len(self.store.get_event(event['id'])['history']), 2)

    def test_import_is_idempotent_and_source_is_preserved_after_restart(self):
        self.store.bind_camera(self.process['id'], 'video:7', '视频七', ACTOR)
        data = dict(process_id=self.process['id'], camera_id='video:7', title='视频告警', description='原始记录', severity='warning')
        first = self.store.create_event(data, ACTOR, 'video_alarm', 'alarm:22', {'original_level': 'high'})
        repeated = IndustrialService(self.path).create_event(data, ACTOR, 'video_alarm', 'alarm:22', {'original_level': 'changed'})
        self.assertEqual(first['id'], repeated['id'])
        self.assertEqual(repeated['source_snapshot'], {'original_level': 'high'})
        self.assertEqual(len(repeated['history']), 1)
        other = self.store.save_process(process_data('PA-OTHER'), ACTOR)
        self.assert_error(409, self.store.create_event, {**data, 'process_id': other['id']}, ACTOR, 'video_alarm', 'alarm:22', {})

    def test_pagination_filters_and_blank_actions(self):
        for i in range(3): self.event(title=f'事件{i}')
        self.assertEqual(len(self.store.list_events(page_size=2)['rows']), 2)
        self.assertEqual(self.store.list_events(page=2, page_size=2)['total'], 3)
        self.assertEqual(self.store.list_events(status='closed')['rows'], [])
        self.assertEqual(self.store.list_events()['counts']['pending'], 3)
        self.assert_error(400, self.store.act, 1, 'claim', 1, '  ', ACTOR)
        self.assert_error(404, self.store.get_event, 999)


try:
    from fastapi import FastAPI, Header, HTTPException
    from fastapi.testclient import TestClient
    API_AVAILABLE = True
except ImportError:
    API_AVAILABLE = False


@unittest.skipUnless(API_AVAILABLE, 'FastAPI/httpx test dependencies are not installed')
class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        module = ModuleType('module_admin.service.login_service')
        class Login:
            @staticmethod
            def get_current_user(authorization: str = Header(default='')):
                permissions = {
                    'reader': ['industrial:process:list'],
                    'editor': ['industrial:process:list', 'industrial:process:edit'],
                    'handler': ['industrial:process:list', 'industrial:event:handle'],
                    'reviewer': ['industrial:process:list', 'industrial:event:review'],
                    'admin': ['*:*:*'],
                }
                token = authorization.removeprefix('Bearer ')
                if token not in permissions: raise HTTPException(401, '请先登录')
                return SimpleNamespace(permissions=permissions[token], user=SimpleNamespace(user_id=20 if token == 'reviewer' else 10, user_name=token))
        module.LoginService = Login
        with patch.dict(sys.modules, {'module_admin.service.login_service': module}):
            from module_industrial import controller
        cls.controller = controller

    def setUp(self):
        self.temp = TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.store = IndustrialService(Path(self.temp.name)/'api.sqlite3')
        self.app = FastAPI(); self.app.include_router(self.controller.router)
        self.app.dependency_overrides[self.controller.get_service] = lambda: self.store
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)

    def request(self, method, path, token='admin', **kwargs):
        headers = {'Authorization': f'Bearer {token}'} if token else {}
        return self.client.request(method, '/industrial'+path, headers=headers, **kwargs)

    def test_login_read_and_write_permissions_and_strict_body(self):
        self.assertEqual(self.request('GET', '/processes', None).status_code, 401)
        self.assertEqual(self.request('GET', '/processes', 'reader').status_code, 200)
        self.assertEqual(self.request('POST', '/processes', 'reader', json=process_data()).status_code, 403)
        result = self.request('POST', '/processes', 'editor', json=process_data())
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(self.request('POST', '/processes', json={**process_data('P2'), 'created_by': 'spoof'}).status_code, 422)
        self.assertEqual(self.request('PUT', '/processes/1', json=process_data()).status_code, 400)

    def test_camera_binding_uses_server_catalog_and_rejects_unknown(self):
        self.store.save_process(process_data(), ACTOR)
        with patch.object(self.controller, 'get_cameras', AsyncMock(return_value={'cameras': [{'camera_id':'local', 'name':'真实设备'}]})):
            self.assertEqual(self.request('PUT', '/processes/1/binding', 'reader', json={'camera_id':'local'}).status_code, 403)
            self.assertEqual(self.request('PUT', '/processes/1/binding', json={'camera_id':'unknown'}).status_code, 404)
            result = self.request('PUT', '/processes/1/binding', json={'camera_id':'local'})
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(self.store.list_bindings()[0]['camera_name'], '真实设备')

    def test_import_reads_original_alarm_and_deduplicates(self):
        self.store.save_process(process_data(), ACTOR)
        self.store.bind_camera(1, 'video:7', '视频七', ACTOR)
        original = {'alarm_id':9,'vid_id':7,'vid_name':'视频七','alarm_code':'GAS','alarm_content':'{"level":"high"}'}
        with patch.object(self.controller, 'get_alarm', AsyncMock(return_value=original)):
            result = self.request('POST', '/events/import-alarm', 'handler', json={'process_id':1,'alarm_id':9})
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(result.json()['data']['source_snapshot'], original)
            repeated = self.request('POST', '/events/import-alarm', 'handler', json={'process_id':1,'alarm_id':9})
            self.assertEqual(result.json()['data']['id'], repeated.json()['data']['id'])
            self.assertEqual(self.store.list_events()['total'], 1)

    def test_http_workflow_enforces_review_permission_and_conflict(self):
        self.store.save_process(process_data(), ACTOR)
        body = {'process_id':1,'title':'异常','description':'待核实','severity':'warning'}
        self.assertEqual(self.request('POST', '/events', 'reader', json=body).status_code, 403)
        created = self.request('POST', '/events', 'handler', json=body)
        self.assertEqual(created.status_code, 200, created.text)
        for action, version in [('claim',1), ('resolve',2)]:
            r = self.request('POST', '/events/1/action', 'handler', json={'action':action,'version':version,'note':'现场确认'})
            self.assertEqual(r.status_code, 200, r.text)
        denied = self.request('POST', '/events/1/action', 'handler', json={'action':'close','version':3,'note':'越权'})
        self.assertEqual(denied.status_code, 403)
        closed = self.request('POST', '/events/1/action', 'reviewer', json={'action':'close','version':3,'note':'复核通过'})
        self.assertEqual(closed.status_code, 200, closed.text)
        self.assertEqual(closed.json()['data']['status'], 'closed')
        stale = self.request('POST', '/events/1/action', 'reviewer', json={'action':'close','version':3,'note':'重复'})
        self.assertEqual(stale.status_code, 409)


if __name__ == '__main__': unittest.main(verbosity=2)
