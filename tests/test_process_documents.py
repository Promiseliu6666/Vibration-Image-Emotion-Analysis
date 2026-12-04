"""Synthetic process-document workflow tests; no plant services or real model calls."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
from unittest.mock import patch
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'ruoyi-fastapi-backend'))
from module_industrial.service import IndustrialService
from module_knowledge.service import KnowledgeError, KnowledgeService
from module_process_document.generator import DocumentGenerator
from module_process_document.service import ProcessDocumentService

ACTOR = {'id': 1, 'name': '测试编制员'}
MODEL_ENV = dict(PROCESS_DOC_BASE_URL='https://example.invalid/v1', PROCESS_DOC_API_KEY='TEST-KEY', PROCESS_DOC_MODEL='test-model')


class ProcessDocumentTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.env = patch.dict('os.environ', {k: '' for k in MODEL_ENV})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.knowledge = KnowledgeService(Path(self.temp.name) / 'knowledge.sqlite3')
        self.industrial = IndustrialService(Path(self.temp.name) / 'industrial.sqlite3')
        self.process = self.industrial.save_process(dict(code='PA-01', name='过滤', unit='测试装置', station='巡检点',
            equipment='F-101', owner='测试岗位', route='undetermined', enabled=True, sop='TEST-SOP', notes=''), ACTOR)
        self.service = ProcessDocumentService(self.knowledge, self.industrial)

    def source(self, revision='R1', scope='测试装置', publish=True):
        doc = self.knowledge.create_document(dict(doc_key='SOURCE', revision=revision, title='F-101过滤巡检', scope=scope),
            [{'location': '测试第2节', 'text': 'F-101过滤巡检应记录设备标识与差压。异常记录须提交当班负责人核查。'}], ACTOR)
        return self.knowledge.transition(doc['id'], 'publish', doc['version'], ACTOR) if publish else doc

    def create(self, **kwargs):
        return self.service.create_job(kwargs.get('process_id', self.process['id']), kwargs.get('scope', '测试装置'), kwargs.get('document_type', 'sop'), ACTOR)

    def generate(self, job=None):
        job = job or self.create()
        return self.service.generate(job['id'], job['version'], job['outline'], ACTOR)

    def save(self, ready, **kwargs):
        return self.service.save(ready['id'], ready['version'], kwargs.get('title', ready['title']),
            kwargs.get('doc_key', 'GENERATED'), kwargs.get('revision', 'D1'), kwargs.get('content', ready['content']), ACTOR)

    def assert_error(self, status, fn, *args, **kwargs):
        with self.assertRaises(KnowledgeError) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.status_code, status, ctx.exception.message)

    def test_template_generation_snapshots_published_evidence_and_persists(self):
        source = self.source()
        self.source(scope='其他装置')
        self.source(revision='D0', publish=False)
        job = self.create()
        self.assertEqual(job['status'], 'outline_review')
        self.assertEqual({s['document_id'] for s in job['sources']}, {source['id']})
        updated = dict(self.process, name='新工序名称', enabled=True)
        self.industrial.save_process(updated, ACTOR, self.process['id'])
        ready = self.generate(job)
        self.assertEqual(ready['mode'], 'template')
        self.assertEqual(ready['status'], 'draft_ready')
        self.assertIn('F-101过滤巡检应记录', ready['content'])
        self.assertIn('R1', ready['content'])
        self.assertIn('[待确认]', ready['content'])
        self.assertEqual(ready['process_snapshot']['name'], '过滤')
        reopened = ProcessDocumentService(KnowledgeService(self.knowledge.path), self.industrial)
        self.assertEqual(reopened.get_job(job['id'])['content'], ready['content'])
        self.assertEqual([h['action'] for h in reopened.get_job(job['id'])['history']], ['create', 'approve_outline', 'generate'])

    def test_no_evidence_stays_explicitly_an_empty_template_even_with_model_configured(self):
        self.source(scope='其他装置')
        with patch.dict('os.environ', MODEL_ENV), patch('httpx.Client') as client:
            ready = self.generate()
        client.assert_not_called()
        self.assertEqual(ready['sources'], [])
        self.assertEqual(ready['mode'], 'template')
        self.assertIn('未检索到适用的已发布资料', ready['content'])
        self.assertNotIn('F-101过滤巡检应记录', ready['content'])

    def test_generated_draft_not_searchable_until_existing_publish_flow(self):
        self.source()
        ready = self.generate()
        saved = self.save(ready, content=ready['content'] + '\n人工核对后的特别测试说明。')
        doc = self.knowledge.get_document(saved['knowledge_document_id'])
        self.assertEqual(doc['state'], 'draft')
        self.assertEqual(doc['scope'], '测试装置')
        self.assertTrue(any(s['location'].startswith('生成任务溯源') for s in doc['sections']))
        self.assertEqual(self.knowledge.search('特别测试说明', '测试装置'), [])
        self.assertEqual(self.industrial.list_processes()[0]['sop'], 'TEST-SOP')
        self.knowledge.transition(doc['id'], 'publish', doc['version'], ACTOR)
        self.assertTrue(self.knowledge.search('特别测试说明', '测试装置'))

    def test_duplicate_save_is_idempotent_and_changed_retry_is_rejected(self):
        ready = self.generate()
        first = self.save(ready)
        second = self.save(ready)
        self.assertEqual(first['knowledge_document_id'], second['knowledge_document_id'])
        self.assertEqual(len(self.knowledge.list_documents()), 1)
        self.assert_error(409, self.save, ready, content=ready['content'] + '更改')
        self.assert_error(409, self.service.generate, first['id'], first['version'], first['outline'], ACTOR)

    def test_duplicate_document_metadata_rolls_back_entire_save(self):
        self.knowledge.create_document(dict(doc_key='GENERATED', revision='D1', title='已有草稿', scope='测试装置'), [{'text':'已有文档正文'}], ACTOR)
        ready = self.generate()
        self.assert_error(409, self.save, ready)
        current = self.service.get_job(ready['id'])
        self.assertEqual(current['status'], 'draft_ready')
        self.assertIsNone(current['knowledge_document_id'])
        self.assertEqual(len(self.knowledge.list_documents()), 1)

    def test_replaced_and_retired_sources_block_generation_or_save(self):
        old = self.source()
        job = self.create()
        self.source(revision='R2')
        self.assert_error(409, self.generate, job)
        ready = self.generate()
        current = self.knowledge.get_document(ready['sources'][0]['document_id'])
        self.knowledge.transition(current['id'], 'retire', current['version'], ACTOR)
        self.assert_error(409, self.save, ready)
        self.assertEqual(self.service.get_job(ready['id'])['status'], 'draft_ready')

    def test_versions_outline_and_disabled_process_validation(self):
        job = self.create()
        self.assert_error(409, self.service.generate, job['id'], 999, job['outline'], ACTOR)
        for outline in ([], ['重复', '重复'], ['x' * 121], ['   '], ['标题'] * 13):
            self.assert_error(400, self.service.generate, job['id'], job['version'], outline, ACTOR)
        self.assert_error(409, self.save, job, content='测试正文')
        data = dict(self.process, enabled=False)
        self.industrial.save_process(data, ACTOR, self.process['id'])
        self.assert_error(409, self.create)
        self.assertEqual(self.generate(job)['status'], 'draft_ready')  # An existing fixed snapshot can finish.

    def test_partial_model_configuration_is_visible_and_not_silently_ignored(self):
        with patch.dict('os.environ', {'PROCESS_DOC_API_KEY': 'TEST-SECRET'}):
            config = self.service.config()
            self.assertTrue(config['configuration_error'])
            self.assertNotIn('TEST-SECRET', json.dumps(config))
            self.assert_error(503, self.create)
        with patch.dict('os.environ', {**MODEL_ENV, 'PROCESS_DOC_BASE_URL': 'https://user:password@example.invalid/v1'}):
            self.assert_error(503, self.create)

    def test_concurrent_generation_and_stale_restart_lease(self):
        job = self.create()
        entered, finish = threading.Event(), threading.Event()
        base = self.service.generator.generate
        def blocked(*args):
            entered.set()
            if not finish.wait(5):
                raise RuntimeError('test timeout')
            return base(*args)
        with patch.object(self.service.generator, 'generate', side_effect=blocked), ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(self.generate, job)
            self.assertTrue(entered.wait(5))
            current = self.service.get_job(job['id'])
            self.assertEqual(current['status'], 'generating')
            self.assert_error(409, self.generate, current)
            finish.set()
            self.assertEqual(future.result(timeout=5)['status'], 'draft_ready')
        with self.service.transaction() as db:
            db.execute("UPDATE process_document_runs SET status='generating',lease_until=? WHERE id=?", (time.time() - 1, job['id']))
        current = self.service.get_job(job['id'])
        self.assertTrue(current['can_retry'])
        self.assertEqual(self.generate(current)['status'], 'draft_ready')

    def test_unexpected_generation_error_is_persisted_without_secret_and_can_retry(self):
        job = self.create()
        with patch.object(self.service.generator, 'generate', side_effect=RuntimeError('TEST-PRIVATE-SECRET')):
            self.assert_error(502, self.generate, job)
        failed = self.service.get_job(job['id'])
        self.assertEqual(failed['status'], 'failed')
        self.assertNotIn('TEST-PRIVATE-SECRET', json.dumps(failed))
        self.assertTrue(failed['can_retry'])
        self.assertEqual(self.generate(failed)['status'], 'draft_ready')

    def test_source_retired_during_model_call_cannot_become_successful_draft(self):
        source = self.source()
        job = self.create()
        original = self.service.generator.generate
        def retired_during(*args):
            result = original(*args)
            self.knowledge.transition(source['id'], 'retire', source['version'], ACTOR)
            return result
        with patch.object(self.service.generator, 'generate', side_effect=retired_during):
            self.assert_error(409, self.generate, job)
        self.assertEqual(self.service.get_job(job['id'])['status'], 'failed')

    def test_mock_model_request_uses_structured_evidence_and_preserves_reference_ids(self):
        import httpx
        self.source()
        job = self.create()
        def respond(request):
            body = json.loads(request.content)
            self.assertEqual(body['model'], 'test-model')
            self.assertNotIn('tools', body)
            payload = json.loads(body['messages'][1]['content'])
            self.assertEqual(payload['sources'][0]['source_id'], 1)
            chapters = [{'title': title, 'content': '记录设备标识与差压。', 'source_ids': [1]} for title in job['outline']]
            return httpx.Response(200, json={'choices': [{'message': {'content': json.dumps({'chapters': chapters}, ensure_ascii=False)}}]})
        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch.dict('os.environ', MODEL_ENV), patch('httpx.Client', return_value=client):
            ready = self.generate(job)
        self.assertEqual(ready['mode'], 'model')
        self.assertIn('依据：[S1]', ready['content'])

    def test_model_failure_never_silently_downgrades_to_template(self):
        import httpx
        self.source()
        job = self.create()
        client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(500, text='TEST-PROVIDER-SECRET')))
        with patch.dict('os.environ', MODEL_ENV), patch('httpx.Client', return_value=client):
            self.assert_error(502, self.generate, job)
        failed = self.service.get_job(job['id'])
        self.assertEqual(failed['status'], 'failed')
        self.assertNotIn('TEST-PROVIDER-SECRET', failed['error'])
        self.assertEqual(failed['content'], '')

    def test_model_response_cannot_add_chapters_bad_citations_or_unsupported_numbers(self):
        self.source()
        job = self.create()
        generator = DocumentGenerator()
        for chapters in (
            [], [{'title': job['outline'][0], 'content': '现场保持999.5度', 'source_ids': [1]}],
            [{'title': title, 'content': '推测的操作步骤', 'source_ids': []} for title in job['outline']],
            [{'title': title, 'content': '引用不存在的依据', 'source_ids': [999]} for title in job['outline']],
            [{'title': title, 'content': '现场保持999.5度', 'source_ids': [1]} for title in job['outline']],
        ):
            self.assert_error(502, generator.validate_response, json.dumps({'chapters': chapters}),
                              job['title'], job['process_snapshot'], job['outline'], job['sources'])

    def test_small_numeric_claims_require_this_chapters_cited_original_text(self):
        self.source()
        job = self.create()
        sources = job['sources'] + [{**job['sources'][0], 'text': '其他资料中存在8这个数值。'}]
        for sources_for_test in (job['sources'], sources):
            chapters = [{'title': title, 'content': '将压力设置为8 MPa。', 'source_ids': [1]} for title in job['outline']]
            self.assert_error(502, DocumentGenerator.validate_response, json.dumps({'chapters': chapters}),
                              job['title'], {**job['process_snapshot'], 'version': 8}, job['outline'], sources_for_test)
        chapters = [{'title': title, 'content': '1. 记录设备标识。\n2. 记录差压。[S1]', 'source_ids': [1]} for title in job['outline']]
        content = DocumentGenerator.validate_response(json.dumps({'chapters': chapters}),
                     job['title'], job['process_snapshot'], job['outline'], job['sources'])
        self.assertIn('2. 记录差压', content)


if __name__ == '__main__':
    unittest.main(verbosity=2)
