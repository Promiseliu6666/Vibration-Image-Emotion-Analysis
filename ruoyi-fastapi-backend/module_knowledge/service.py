"""Immutable document revisions and local lexical retrieval for a single-plant pilot.

Only published sources are searchable. Uploaded text is evidence, never executable
instructions. This module neither calls models nor performs industrial control.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import json
import re
import sqlite3
import threading
import unicodedata


MAX_TEXT_CHARS = 500_000
MAX_CHUNKS = 2000
CHUNK_CHARS = 900
CHUNK_OVERLAP = 100


class KnowledgeError(Exception):
    def __init__(self, status_code, message):
        super().__init__(message)
        self.status_code, self.message = status_code, message


_QUERY_FILLERS = re.compile(r'请问|小智|帮我|麻烦|能不能|可不可以|有哪些|该如何|为什么|怎么办|如何|怎么|怎样|什么|是否|能否|一下')
_STOP_BIGRAMS = frozenset(('进行', '应该', '需要', '相关', '处理', '问题', '方法', '说明', '一个', '这个', '那个', '哪些', '我们', '你们', '工程', '程师'))


def tokenize(text, query=False):
    """Chinese bigrams plus normalized Latin/equipment identifiers for unicode FTS."""
    value = unicodedata.normalize('NFKC', text).lower()
    if query:
        value = _QUERY_FILLERS.sub(' ', value)
    tokens = []
    for part in re.findall(r'[\u3400-\u9fff]+|[a-z0-9]+(?:[-_./][a-z0-9]+)*', value):
        if re.fullmatch(r'[\u3400-\u9fff]+', part):
            # Unigrams use a prefix to avoid collisions with real bigram tokens.
            tokens.extend('u' + ch for ch in part)
            tokens.extend(part[i:i+2] for i in range(len(part)-1) if part[i:i+2] not in _STOP_BIGRAMS)
        else:
            token = re.sub('[^a-z0-9]', '', part)
            if token:
                tokens.append(token)
    if query:
        # Single characters only help when the whole meaningful query is one noun.
        meaningful = [token for token in tokens if not token.startswith('u') or not re.fullmatch(r'u[\u3400-\u9fff]', token)]
        if meaningful:
            tokens = meaningful
        elif not re.fullmatch(r'[\s?？]*[\u3400-\u9fff][\s?？]*', value):
            tokens = []
    return list(dict.fromkeys(tokens)) if query else tokens


class KnowledgeService:
    def __init__(self, path=None):
        self.path = Path(path) if path else Path(__file__).resolve().parents[1] / '.runtime/knowledge.sqlite3'
        self.lock = threading.RLock()

    @staticmethod
    def now():
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def text(value, label, maximum, default=None):
        if value is None and default is not None:
            value = default
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > maximum:
            raise KnowledgeError(400, f'{label}不能为空且不能超过{maximum}字')
        value = value.strip()
        if any(ord(ch) < 32 for ch in value):
            raise KnowledgeError(400, f'{label}包含无效控制字符')
        return value

    @classmethod
    def actor(cls, value):
        if not isinstance(value, dict) or type(value.get('id')) is not int or value['id'] <= 0:
            raise KnowledgeError(401, '登录身份无效')
        return {'id': value['id'], 'name': cls.text(value.get('name'), '操作人', 80)}

    @contextmanager
    def transaction(self):
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            db = sqlite3.connect(self.path, timeout=15, isolation_level=None)
            db.row_factory = sqlite3.Row
            try:
                db.execute('PRAGMA foreign_keys=ON')
                db.execute('PRAGMA busy_timeout=15000')
                db.execute('PRAGMA journal_mode=WAL')
                db.executescript('''
                    CREATE TABLE IF NOT EXISTS knowledge_documents (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        doc_key TEXT NOT NULL, revision TEXT NOT NULL, title TEXT NOT NULL,
                        scope TEXT NOT NULL, filename TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'draft',
                        version INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                        UNIQUE(doc_key,scope,revision)
                    );
                    CREATE TABLE IF NOT EXISTS knowledge_chunks (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        document_id INTEGER NOT NULL REFERENCES knowledge_documents(id),
                        ordinal INTEGER NOT NULL, location TEXT NOT NULL, text TEXT NOT NULL,
                        UNIQUE(document_id,ordinal)
                    );
                    CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_index USING fts5(tokens);
                    CREATE TABLE IF NOT EXISTS knowledge_audit (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        document_id INTEGER NOT NULL REFERENCES knowledge_documents(id),
                        action TEXT NOT NULL, actor_id INTEGER NOT NULL, actor_name TEXT NOT NULL,
                        note TEXT NOT NULL, created_at TEXT NOT NULL
                    );
                    CREATE UNIQUE INDEX IF NOT EXISTS knowledge_one_published
                        ON knowledge_documents(doc_key,scope) WHERE state='published';
                    CREATE INDEX IF NOT EXISTS knowledge_document_state ON knowledge_documents(state,scope,id);
                    CREATE INDEX IF NOT EXISTS knowledge_chunk_document ON knowledge_chunks(document_id,ordinal);
                ''')
                db.execute('BEGIN IMMEDIATE')
                yield db
                db.commit()
            except sqlite3.IntegrityError as exc:
                db.rollback()
                raise KnowledgeError(409, '相同文档编号、适用范围和修订号已存在，或记录已发生变化') from exc
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()

    @staticmethod
    def _row(db, key):
        row = db.execute('SELECT d.*,COUNT(c.id) AS chunk_count FROM knowledge_documents d LEFT JOIN knowledge_chunks c ON c.document_id=d.id WHERE d.id=? GROUP BY d.id', (key,)).fetchone()
        if row is None:
            raise KnowledgeError(404, '知识文档不存在')
        return dict(row)

    def _log(self, db, key, action, actor, note=''):
        db.execute('INSERT INTO knowledge_audit(document_id,action,actor_id,actor_name,note,created_at) VALUES(?,?,?,?,?,?)',
                   (key, action, actor['id'], actor['name'], note, self.now()))

    @staticmethod
    def split_sections(sections):
        if not isinstance(sections, list) or not sections:
            raise KnowledgeError(400, '文档没有可索引正文')
        if len(sections) > MAX_CHUNKS:
            raise KnowledgeError(413, '文档段落过多，请拆分后上传')
        total, chunks = 0, []
        for index, section in enumerate(sections):
            if not isinstance(section, dict) or not isinstance(section.get('text'), str):
                raise KnowledgeError(400, '文档正文格式无效')
            value = section['text'].replace('\x00', '').strip()
            total += len(value)
            if total > MAX_TEXT_CHARS:
                raise KnowledgeError(413, '文档正文超过50万字，请拆分后上传')
            location = KnowledgeService.text(section.get('location', f'第{index+1}段'), '来源位置', 120)
            if not value:
                continue
            start, segment = 0, 0
            while start < len(value):
                end = min(len(value), start + CHUNK_CHARS)
                if end < len(value):
                    # Prefer a nearby sentence boundary, retaining bounded overlap.
                    boundaries = [value.rfind(ch, start+CHUNK_CHARS//2, end) for ch in ('。', '\n', '；', '. ')]
                    boundary = max(boundaries)
                    if boundary > start:
                        end = boundary + 1
                segment += 1
                chunks.append({'location': location if start == 0 and end == len(value) else f'{location} · 片段{segment}', 'text': value[start:end].strip()})
                if len(chunks) > MAX_CHUNKS:
                    raise KnowledgeError(413, '文档切片超过2000段，请拆分后上传')
                if end == len(value):
                    break
                start = max(start + 1, end - CHUNK_OVERLAP)
        if not chunks or not any(tokenize(c['text']) for c in chunks):
            raise KnowledgeError(400, '文档没有可检索正文；扫描件需先进行OCR并核对')
        return chunks

    def create_document(self, metadata, sections, actor):
        with self.transaction() as db:
            return self.create_document_in_transaction(db, metadata, sections, actor)

    def create_document_in_transaction(self, db, metadata, sections, actor):
        """Create a draft inside an existing knowledge transaction (including audit/index)."""
        actor = self.actor(actor)
        if not isinstance(metadata, dict):
            raise KnowledgeError(400, '文档元数据格式无效')
        clean = {key: self.text(metadata.get(key), label, limit, default) for key, label, limit, default in (
            ('doc_key', '文档编号', 80, None), ('revision', '修订号', 40, None),
            ('title', '文档标题', 160, None), ('scope', '适用范围', 120, '通用'),
            ('filename', '文件名', 255, '手工录入.txt'))}
        chunks = self.split_sections(sections)
        stamp = self.now()
        key = db.execute('INSERT INTO knowledge_documents(doc_key,revision,title,scope,filename,created_at,updated_at) VALUES(?,?,?,?,?,?,?)',
                         (*clean.values(), stamp, stamp)).lastrowid
        for ordinal, chunk in enumerate(chunks, 1):
            chunk_id = db.execute('INSERT INTO knowledge_chunks(document_id,ordinal,location,text) VALUES(?,?,?,?)',
                                  (key, ordinal, chunk['location'], chunk['text'])).lastrowid
            tokens = tokenize(clean['title']) * 2 + tokenize(chunk['text'])
            db.execute('INSERT INTO knowledge_index(rowid,tokens) VALUES(?,?)', (chunk_id, ' '.join(tokens)))
        self._log(db, key, 'create', actor, json.dumps(clean, ensure_ascii=False))
        return self._row(db, key)

    def list_documents(self):
        with self.transaction() as db:
            return [dict(row) for row in db.execute('SELECT d.*,COUNT(c.id) AS chunk_count FROM knowledge_documents d LEFT JOIN knowledge_chunks c ON c.document_id=d.id GROUP BY d.id ORDER BY d.id DESC')]

    def get_document(self, key):
        with self.transaction() as db:
            result = self._row(db, key)
            result['chunks'] = [dict(row) for row in db.execute('SELECT id AS chunk_id,location,text FROM knowledge_chunks WHERE document_id=? ORDER BY ordinal', (key,))]
            result['sections'] = [{'location': row['location'], 'text': row['text']} for row in result['chunks']]
            result['history'] = [dict(row) for row in db.execute('SELECT id,action,actor_id,actor_name,note,created_at FROM knowledge_audit WHERE document_id=? ORDER BY id', (key,))]
            return result

    def transition(self, key, action, version, actor):
        actor = self.actor(actor)
        if action not in ('publish', 'retire'):
            raise KnowledgeError(400, '不支持的文档操作')
        if type(version) is not int or version < 1:
            raise KnowledgeError(400, '须携带有效文档版本')
        with self.transaction() as db:
            document = self._row(db, key)
            if document['version'] != version:
                raise KnowledgeError(409, '文档已被更新，请刷新后重试')
            if action == 'publish' and document['state'] != 'draft':
                raise KnowledgeError(409, '只有草稿可以发布；请为修订内容建立新版本')
            if action == 'retire' and document['state'] == 'retired':
                raise KnowledgeError(409, '文档已停用')
            stamp = self.now()
            if action == 'publish':
                superseded = db.execute("SELECT id FROM knowledge_documents WHERE doc_key=? AND scope=? AND state='published' AND id<>?", (document['doc_key'], document['scope'], key)).fetchall()
                for old in superseded:
                    db.execute("UPDATE knowledge_documents SET state='retired',version=version+1,updated_at=? WHERE id=?", (stamp, old['id']))
                    self._log(db, old['id'], 'superseded', actor, f'被文档 #{key} 的修订号 {document["revision"]} 替代')
            state = 'published' if action == 'publish' else 'retired'
            db.execute('UPDATE knowledge_documents SET state=?,version=version+1,updated_at=? WHERE id=?', (state, stamp, key))
            self._log(db, key, action, actor)
            return self._row(db, key)

    def search(self, question, scope='通用', limit=5):
        question = self.text(re.sub(r'\s+', ' ', question) if isinstance(question, str) else question, '问题', 2000)
        scope = self.text(scope, '适用范围', 120, '通用')
        if type(limit) is not int or not 1 <= limit <= 10:
            raise KnowledgeError(400, '检索数量须为1至10')
        terms = tokenize(question, query=True)
        if not terms:
            return []
        # Terms are generated alphanumeric/CJK tokens, quoted separately for FTS.
        query = ' OR '.join('"' + term.replace('"', '""') + '"' for term in terms)
        identifiers = {term for term in terms if re.search('[a-z]', term) and re.search('[0-9]', term)}
        with self.transaction() as db:
            rows = db.execute('''SELECT c.id AS chunk_id,c.document_id,d.title,d.doc_key,d.revision,d.scope,c.location,c.text,
                    bm25(knowledge_index) AS rank
                FROM knowledge_index JOIN knowledge_chunks c ON c.id=knowledge_index.rowid
                JOIN knowledge_documents d ON d.id=c.document_id
                WHERE knowledge_index MATCH ? AND d.state='published' AND d.scope IN (?, '通用')
                ORDER BY rank,c.id LIMIT 100''', (query, scope)).fetchall()
            hits = []
            for row in rows:
                result = dict(row)
                content_terms = set(tokenize(result['text']))
                body_terms = content_terms | set(tokenize(result['title']))
                matched = set(terms) & body_terms
                coverage = len(matched) / len(terms)
                minimum_matches = 1 if len(terms) <= 2 else 2
                if not set(terms).intersection(content_terms) or len(matched) < minimum_matches or coverage < 0.30 or (identifiers and not identifiers.intersection(body_terms)):
                    continue
                # Coverage is legible to the caller; BM25 breaks ties locally.
                result['score'] = round(coverage, 4)
                result['_rank'] = result.pop('rank')
                hits.append(result)
            hits.sort(key=lambda row: (-row['score'], row['_rank'], row['chunk_id']))
            chosen = hits[:limit]
            if identifiers:
                covered = set()
                for result in chosen:
                    covered.update(tokenize(result['title'] + '\n' + result['text']))
                # A comparison or joint question must not reuse one device's
                # procedure for a second device that has no selected evidence.
                if not identifiers.issubset(covered):
                    return []
            for result in chosen:
                del result['_rank']
            return chosen

    def sources_current(self, chunk_ids):
        if not isinstance(chunk_ids, list) or not chunk_ids or any(type(key) is not int or key <= 0 for key in chunk_ids):
            return False
        keys = list(set(chunk_ids))
        with self.transaction() as db:
            count = db.execute(f'''SELECT COUNT(*) FROM knowledge_chunks c JOIN knowledge_documents d ON d.id=c.document_id
                WHERE c.id IN ({','.join('?' for _ in keys)}) AND d.state='published' ''', keys).fetchone()[0]
            return count == len(keys)


service = KnowledgeService()
