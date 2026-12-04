"""Persisted review/generation jobs in the existing knowledge database."""
from __future__ import annotations

from contextlib import contextmanager
import json
import time
from uuid import uuid4

from module_knowledge.service import KnowledgeError
from module_process_document.generator import DocumentGenerator, DOCUMENT_TYPES, OUTLINES, MAX_CONTENT, source_appendix


class ProcessDocumentService:
    def __init__(self, knowledge, industrial, generator=None):
        self.knowledge = knowledge
        self.industrial = industrial
        self.generator = generator or DocumentGenerator()

    @contextmanager
    def transaction(self):
        with self.knowledge.transaction() as db:
            db.execute('''CREATE TABLE IF NOT EXISTS process_document_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT, process_id INTEGER NOT NULL,
                process_snapshot TEXT NOT NULL, scope TEXT NOT NULL, document_type TEXT NOT NULL,
                title TEXT NOT NULL, status TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1,
                outline TEXT NOT NULL, sources TEXT NOT NULL, content TEXT NOT NULL DEFAULT '',
                error TEXT NOT NULL DEFAULT '', mode TEXT NOT NULL,
                knowledge_document_id INTEGER REFERENCES knowledge_documents(id),
                attempt TEXT NOT NULL DEFAULT '', lease_until REAL NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            )''')
            db.execute('''CREATE TABLE IF NOT EXISTS process_document_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INTEGER NOT NULL REFERENCES process_document_runs(id),
                action TEXT NOT NULL, actor_id INTEGER NOT NULL, actor_name TEXT NOT NULL,
                note TEXT NOT NULL, created_at TEXT NOT NULL
            )''')
            yield db

    def config(self):
        return self.generator.config()

    def _config(self):
        config = self.config()
        if config.get('configuration_error'):
            raise KnowledgeError(503, config['configuration_error'])
        return config

    @staticmethod
    def _dump(value):
        return json.dumps(value, ensure_ascii=False)

    @staticmethod
    def _row(db, key):
        row = db.execute('SELECT * FROM process_document_runs WHERE id=?', (key,)).fetchone()
        if row is None:
            raise KnowledgeError(404, '工艺文档任务不存在')
        result = dict(row)
        for field in ('process_snapshot', 'outline', 'sources'):
            result[field] = json.loads(result[field])
        result.pop('attempt')
        result.pop('lease_until')
        return result

    def _audit(self, db, key, action, actor, note=''):
        db.execute('INSERT INTO process_document_audit(run_id,action,actor_id,actor_name,note,created_at) VALUES(?,?,?,?,?,?)',
                   (key, action, actor['id'], actor['name'], note, self.knowledge.now()))

    @staticmethod
    def _version(run, version):
        if type(version) is not int or version < 1:
            raise KnowledgeError(400, '须携带有效任务版本')
        if run['version'] != version:
            raise KnowledgeError(409, '任务已更新，请重新打开任务后重试')

    def _sources_current(self, db, run):
        for source in run['sources']:
            row = db.execute('''SELECT d.state,d.scope,d.revision,c.document_id,c.text,c.location
                FROM knowledge_chunks c JOIN knowledge_documents d ON d.id=c.document_id WHERE c.id=?''',
                             (source['chunk_id'],)).fetchone()
            if (row is None or row['state'] != 'published' or row['scope'] not in (run['scope'], '通用')
                    or row['scope'] != source['scope'] or row['revision'] != source['revision']
                    or row['document_id'] != source['document_id'] or row['text'] != source['text']
                    or row['location'] != source['location']):
                raise KnowledgeError(409, '引用资料已更新、停用或不再适用，请重新创建任务以检索当前资料')

    def list_jobs(self, process_id=None):
        with self.transaction() as db:
            query = 'SELECT id FROM process_document_runs'
            args = ()
            if process_id is not None:
                query += ' WHERE process_id=?'
                args = (process_id,)
            rows = db.execute(query + ' ORDER BY id DESC LIMIT 100', args).fetchall()
            return [self._row(db, row['id']) for row in rows]

    def get_job(self, key):
        with self.transaction() as db:
            run = self._row(db, key)
            run['history'] = [dict(row) for row in db.execute('''SELECT action,actor_id,actor_name,note,created_at
                FROM process_document_audit WHERE run_id=? ORDER BY id''', (key,))]
            lease = db.execute('SELECT lease_until FROM process_document_runs WHERE id=?', (key,)).fetchone()[0]
            run['can_retry'] = run['status'] == 'failed' or (run['status'] == 'generating' and lease < time.time())
            return run

    def create_job(self, process_id, scope, document_type, actor):
        actor = self.knowledge.actor(actor)
        config = self._config()
        if type(process_id) is not int or process_id <= 0:
            raise KnowledgeError(400, '请选择有效工序')
        if document_type not in DOCUMENT_TYPES:
            raise KnowledgeError(400, '文档类型无效')
        scope = self.knowledge.text(scope, '适用范围', 120)
        with self.industrial.transaction() as db:
            process = self.industrial.row(db, 'processes', process_id)
            if not process['enabled']:
                raise KnowledgeError(409, '已停用工序不能创建新的文档任务')
        # Equipment identifiers stay in the query: do not broaden a failed
        # equipment-specific search into a different device's procedure.
        question = ' '.join(str(process[k]) for k in ('name', 'equipment') if process[k])
        sources = self.knowledge.search(question, scope, limit=8)
        title = f"{process['name']}{DOCUMENT_TYPES[document_type]}草稿"
        stamp = self.knowledge.now()
        with self.transaction() as db:
            provisional = dict(scope=scope, sources=sources)
            self._sources_current(db, provisional)
            key = db.execute('''INSERT INTO process_document_runs
                (process_id,process_snapshot,scope,document_type,title,status,outline,sources,mode,created_at,updated_at)
                VALUES(?,?,?,?,?,'outline_review',?,?,?,?,?)''',
                (process_id, self._dump(process), scope, document_type, title,
                 self._dump(OUTLINES[document_type]), self._dump(sources), config['mode'], stamp, stamp)).lastrowid
            self._audit(db, key, 'create', actor, self._dump({'process_version': process['version'],
                        'source_ids': [s['chunk_id'] for s in sources], 'scope': scope, 'mode': config['mode']}))
            return self._row(db, key)

    def generate(self, key, version, outline, actor):
        actor = self.knowledge.actor(actor)
        self._config()
        if not isinstance(outline, list) or not 1 <= len(outline) <= 12:
            raise KnowledgeError(400, '大纲须包含1至12个章节')
        outline = [self.knowledge.text(value, '章节标题', 120) for value in outline]
        if len(set(outline)) != len(outline):
            raise KnowledgeError(400, '大纲章节标题不能重复')
        attempt = str(uuid4())
        with self.transaction() as db:
            run = self._row(db, key)
            self._version(run, version)
            if run['status'] == 'saved':
                raise KnowledgeError(409, '任务已存入知识库，请新建任务进行修订')
            lease = db.execute('SELECT lease_until FROM process_document_runs WHERE id=?', (key,)).fetchone()[0]
            if run['status'] == 'generating' and lease > time.time():
                raise KnowledgeError(409, '该任务正在生成，请稍后刷新')
            self._sources_current(db, run)
            db.execute('''UPDATE process_document_runs SET status='generating',outline=?,content='',error='',
                version=version+1,attempt=?,lease_until=?,updated_at=? WHERE id=?''',
                       (self._dump(outline), attempt, time.time() + 180, self.knowledge.now(), key))
            self._audit(db, key, 'approve_outline', actor, self._dump(outline))
        try:
            result = self.generator.generate(run['title'], run['process_snapshot'], outline, run['sources'], run['document_type'])
            if (not isinstance(result, dict) or result.get('mode') not in ('template', 'model')
                    or not isinstance(result.get('content'), str) or not result['content'].strip()
                    or len(result['content']) > MAX_CONTENT):
                raise KnowledgeError(502, '生成结果无效或超过10万字，请减少章节后重试')
            with self.transaction() as db:
                current = db.execute('SELECT attempt,status FROM process_document_runs WHERE id=?', (key,)).fetchone()
                if current['attempt'] != attempt or current['status'] != 'generating':
                    raise KnowledgeError(409, '生成任务已被重新发起，本次结果未覆盖当前任务')
                self._sources_current(db, run)
                db.execute('''UPDATE process_document_runs SET status='draft_ready',content=?,mode=?,error='',
                    version=version+1,lease_until=0,updated_at=? WHERE id=?''',
                           (result['content'], result['mode'], self.knowledge.now(), key))
                self._audit(db, key, 'generate', actor, result['mode'])
                return self._row(db, key)
        except Exception as exc:
            error = exc.message if isinstance(exc, KnowledgeError) else '生成失败，请稍后重试'
            with self.transaction() as db:
                changed = db.execute('''UPDATE process_document_runs SET status='failed',error=?,
                    version=version+1,lease_until=0,updated_at=? WHERE id=? AND attempt=? AND status='generating' ''',
                                     (error, self.knowledge.now(), key, attempt)).rowcount
                if changed:
                    self._audit(db, key, 'generation_failed', actor, error)
            if isinstance(exc, KnowledgeError):
                raise
            raise KnowledgeError(502, error) from exc

    def save(self, key, version, title, doc_key, revision, content, actor):
        actor = self.knowledge.actor(actor)
        title = self.knowledge.text(title, '文档标题', 160)
        doc_key = self.knowledge.text(doc_key, '文档编号', 80)
        revision = self.knowledge.text(revision, '修订号', 40)
        if not isinstance(content, str) or not content.strip() or len(content) > MAX_CONTENT or '\x00' in content:
            raise KnowledgeError(400, '正文不能为空且不能超过10万字或包含空字符')
        content = content.strip()
        with self.transaction() as db:
            run = self._row(db, key)
            if run['status'] == 'saved':
                existing = self.knowledge._row(db, run['knowledge_document_id'])
                if (existing['title'], existing['doc_key'], existing['revision'], run['content']) != (title, doc_key, revision, content):
                    raise KnowledgeError(409, '任务已保存，修订内容请创建新任务或上传新版本')
                return run  # A retried successful request never creates a second revision.
            self._version(run, version)
            if run['status'] != 'draft_ready':
                raise KnowledgeError(409, '请先确认大纲并完成正文生成')
            self._sources_current(db, run)
            metadata = dict(doc_key=doc_key, revision=revision, title=title, scope=run['scope'],
                            filename=f'process-document-{key}.md')
            provenance = (f"工艺文档生成任务 #{key}；工序台账版本 {run['process_snapshot']['version']}；"
                          f"生成模式 {run['mode']}；人工确认保存，尚未发布。\n" + source_appendix(run['sources']))
            document = self.knowledge.create_document_in_transaction(db, metadata,
                [{'location': '工艺草稿正文', 'text': content}, {'location': '生成任务溯源', 'text': provenance}], actor)
            db.execute('''UPDATE process_document_runs SET status='saved',knowledge_document_id=?,title=?,content=?,
                version=version+1,updated_at=? WHERE id=?''', (document['id'], title, content, self.knowledge.now(), key))
            self._audit(db, key, 'save_draft', actor, self._dump({'document_id': document['id'], 'doc_key': doc_key, 'revision': revision}))
            return self._row(db, key)
