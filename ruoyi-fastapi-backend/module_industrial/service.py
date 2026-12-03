"""Process registry and auditable workflow; never writes to industrial controls."""
from __future__ import annotations
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import json
import re
import sqlite3
import threading


class IndustrialError(Exception):
    def __init__(self, status_code, message):
        super().__init__(message)
        self.status_code, self.message = status_code, message


class IndustrialService:
    def __init__(self, database_path=None):
        self.path = Path(database_path) if database_path else Path(__file__).resolve().parents[1] / '.runtime/industrial.sqlite3'
        self.lock = threading.RLock()

    @contextmanager
    def transaction(self):
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            db = sqlite3.connect(self.path, timeout=15, isolation_level=None)
            db.row_factory = sqlite3.Row
            try:
                db.execute('PRAGMA foreign_keys=ON')
                db.execute('PRAGMA journal_mode=WAL')
                db.executescript('''
                    CREATE TABLE IF NOT EXISTS processes (
                        id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT NOT NULL UNIQUE,
                        unit TEXT NOT NULL, name TEXT NOT NULL, station TEXT NOT NULL,
                        equipment TEXT NOT NULL, owner TEXT NOT NULL, route TEXT NOT NULL,
                        enabled INTEGER NOT NULL, sop TEXT NOT NULL, notes TEXT NOT NULL,
                        version INTEGER NOT NULL DEFAULT 1,
                        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS bindings (
                        camera_id TEXT PRIMARY KEY, camera_name TEXT NOT NULL,
                        process_id INTEGER NOT NULL REFERENCES processes(id),
                        updated_at TEXT NOT NULL, updated_by TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS events (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        process_id INTEGER NOT NULL REFERENCES processes(id),
                        process_snapshot TEXT NOT NULL, title TEXT NOT NULL, description TEXT NOT NULL,
                        severity TEXT NOT NULL, source TEXT NOT NULL, source_key TEXT UNIQUE,
                        camera_id TEXT, source_snapshot TEXT NOT NULL,
                        status TEXT NOT NULL DEFAULT 'pending', assignee_id INTEGER,
                        assignee_name TEXT, resolution TEXT NOT NULL DEFAULT '',
                        version INTEGER NOT NULL DEFAULT 1,
                        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS audit (
                        id INTEGER PRIMARY KEY AUTOINCREMENT, entity TEXT NOT NULL,
                        entity_id INTEGER NOT NULL, action TEXT NOT NULL, actor_id INTEGER NOT NULL,
                        actor_name TEXT NOT NULL, note TEXT NOT NULL, created_at TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS events_filter ON events(process_id, status, id DESC);
                    CREATE INDEX IF NOT EXISTS audit_entity ON audit(entity, entity_id, id);
                ''')
                db.execute('BEGIN IMMEDIATE')
                yield db
                db.commit()
            except sqlite3.IntegrityError as exc:
                db.rollback()
                raise IndustrialError(409, '工序编码或来源记录重复，请刷新后重试') from exc
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()

    @staticmethod
    def now():
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def text(value, label, maximum=200, required=True):
        if not isinstance(value, str) or len(value.strip()) > maximum or (required and not value.strip()):
            raise IndustrialError(400, f'{label}不能为空且不能超过{maximum}字' if required else f'{label}不能超过{maximum}字')
        return value.strip()

    @staticmethod
    def row(db, table, key):
        if table not in ('processes', 'events'):
            raise ValueError('Unknown entity')
        row = db.execute(f'SELECT * FROM {table} WHERE id=?', (key,)).fetchone()
        if row is None:
            raise IndustrialError(404, '记录不存在')
        return dict(row)

    def log(self, db, entity, key, action, actor, note=''):
        db.execute('INSERT INTO audit(entity,entity_id,action,actor_id,actor_name,note,created_at) VALUES(?,?,?,?,?,?,?)',
                   (entity, key, action, actor['id'], actor['name'], note, self.now()))

    @staticmethod
    def check_version(row, version):
        if row['version'] != version:
            raise IndustrialError(409, '记录已被其他人员更新，请刷新后重试')

    def list_processes(self):
        with self.transaction() as db:
            return [dict(r) for r in db.execute('SELECT p.*, (SELECT COUNT(*) FROM bindings b WHERE b.process_id=p.id) AS camera_count FROM processes p ORDER BY p.id DESC')]

    def save_process(self, data, actor, key=None):
        clean = {k: self.text(data.get(k, ''), label, limit, required) for k, label, limit, required in (
            ('code', '工序编码', 40, True), ('unit', '装置', 80, True), ('name', '工序名称', 80, True),
            ('station', '工位', 80, True), ('equipment', '设备', 200, False), ('owner', '责任人', 80, True),
            ('sop', '规程编号或名称', 200, False), ('notes', '备注', 2000, False))}
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,40}', clean['code']):
            raise IndustrialError(400, '工序编码仅支持字母、数字、下划线和短横线')
        if data.get('route') not in ('undetermined', 'wet_acid', 'phosphate_fertilizer', 'yellow_phosphorus', 'other'):
            raise IndustrialError(400, '请选择有效生产路线')
        if type(data.get('enabled')) is not bool:
            raise IndustrialError(400, '启用状态无效')
        clean.update(route=data['route'], enabled=int(data['enabled']), updated_at=self.now())
        with self.transaction() as db:
            if key is None:
                clean['created_at'] = clean['updated_at']
                columns = ','.join(clean)
                key = db.execute(f'INSERT INTO processes({columns}) VALUES({",".join("?" for _ in clean)})', tuple(clean.values())).lastrowid
                action = 'create'
            else:
                old = self.row(db, 'processes', key)
                self.check_version(old, data.get('version'))
                db.execute(f'UPDATE processes SET {",".join(k+"=?" for k in clean)},version=version+1 WHERE id=?', (*clean.values(), key))
                action = 'update'
            self.log(db, 'process', key, action, actor, json.dumps(clean, ensure_ascii=False))
            return self.row(db, 'processes', key)

    def list_bindings(self):
        with self.transaction() as db:
            return [dict(r) for r in db.execute('SELECT b.*,p.code,p.name AS process_name,p.unit,p.station FROM bindings b JOIN processes p ON p.id=b.process_id ORDER BY b.camera_id')]

    def bind_camera(self, process_id, camera_id, camera_name, actor):
        camera_id = self.text(camera_id, '摄像头', 100)
        camera_name = self.text(camera_name, '摄像头名称', 100)
        with self.transaction() as db:
            process = self.row(db, 'processes', process_id)
            if not process['enabled']:
                raise IndustrialError(409, '已停用工序不能绑定摄像头')
            old = db.execute('SELECT process_id FROM bindings WHERE camera_id=?', (camera_id,)).fetchone()
            if old and old['process_id'] != process_id:
                raise IndustrialError(409, '摄像头已绑定其他工序，请先在原工序解绑')
            db.execute('INSERT INTO bindings VALUES(?,?,?,?,?) ON CONFLICT(camera_id) DO UPDATE SET camera_name=excluded.camera_name,updated_at=excluded.updated_at,updated_by=excluded.updated_by',
                       (camera_id, camera_name, process_id, self.now(), actor['name']))
            self.log(db, 'process', process_id, 'bind_camera', actor, camera_id)

    def unbind_camera(self, process_id, camera_id, actor):
        with self.transaction() as db:
            if not db.execute('DELETE FROM bindings WHERE camera_id=? AND process_id=?', (camera_id, process_id)).rowcount:
                raise IndustrialError(404, '绑定不存在或已被修改')
            self.log(db, 'process', process_id, 'unbind_camera', actor, camera_id)

    def create_event(self, data, actor, source='manual', source_key=None, source_snapshot=None):
        title = self.text(data.get('title'), '事件标题', 160)
        description = self.text(data.get('description', ''), '事件说明', 4000)
        if data.get('severity') not in ('info', 'warning', 'critical'):
            raise IndustrialError(400, '事件等级无效')
        with self.transaction() as db:
            if source_key:
                existing = db.execute('SELECT id,process_id FROM events WHERE source_key=?', (source_key,)).fetchone()
                if existing:
                    if existing['process_id'] != data['process_id']:
                        raise IndustrialError(409, '该告警已转入其他工序，不能重复关联')
                    return self.event_detail(db, existing['id'])
            process = self.row(db, 'processes', data['process_id'])
            if not process['enabled']:
                raise IndustrialError(409, '已停用工序不能登记新事件')
            camera_id = data.get('camera_id') or None
            if camera_id and not db.execute('SELECT 1 FROM bindings WHERE camera_id=? AND process_id=?', (camera_id, process['id'])).fetchone():
                raise IndustrialError(409, '摄像头未绑定该工序，请刷新绑定关系')
            stamp = self.now()
            key = db.execute('''INSERT INTO events(process_id,process_snapshot,title,description,severity,source,source_key,camera_id,source_snapshot,created_at,updated_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)''', (process['id'], json.dumps(process, ensure_ascii=False), title, description,
                data['severity'], source, source_key, camera_id, json.dumps(source_snapshot or {}, ensure_ascii=False), stamp, stamp)).lastrowid
            self.log(db, 'event', key, 'create', actor, description)
            return self.event_detail(db, key)

    def list_events(self, process_id=None, status=None, page=1, page_size=20):
        clauses, args = [], []
        if process_id:
            clauses.append('process_id=?')
            args.append(process_id)
        if status:
            if status not in ('pending', 'processing', 'review', 'closed'):
                raise IndustrialError(400, '事件状态无效')
            clauses.append('status=?')
            args.append(status)
        if page < 1 or not 1 <= page_size <= 100:
            raise IndustrialError(400, '分页参数无效')
        where = ' WHERE ' + ' AND '.join(clauses) if clauses else ''
        with self.transaction() as db:
            total = db.execute('SELECT COUNT(*) FROM events' + where, args).fetchone()[0]
            rows = [self.decode_event(dict(r)) for r in db.execute('SELECT * FROM events' + where + ' ORDER BY id DESC LIMIT ? OFFSET ?', (*args, page_size, (page-1)*page_size))]
            counts = {r['status']: r['n'] for r in db.execute('SELECT status,COUNT(*) AS n FROM events GROUP BY status')}
            return {'rows': rows, 'total': total, 'counts': counts}

    @staticmethod
    def decode_event(row):
        for key in ('process_snapshot', 'source_snapshot'):
            row[key] = json.loads(row[key])
        return row

    def event_detail(self, db, key):
        result = self.decode_event(self.row(db, 'events', key))
        result['history'] = [dict(r) for r in db.execute("SELECT * FROM audit WHERE entity='event' AND entity_id=? ORDER BY id", (key,))]
        return result

    def get_event(self, key):
        with self.transaction() as db:
            return self.event_detail(db, key)

    def act(self, key, action, version, note, actor):
        note = self.text(note, '处理说明', 2000)
        with self.transaction() as db:
            event = self.row(db, 'events', key)
            self.check_version(event, version)
            transitions = {'claim': ('pending', 'processing'), 'resolve': ('processing', 'review'),
                           'close': ('review', 'closed'), 'return': ('review', 'processing')}
            if action not in transitions or event['status'] != transitions[action][0]:
                raise IndustrialError(409, '当前状态不允许此操作，请刷新事件')
            assignee_id, assignee_name, resolution = event['assignee_id'], event['assignee_name'], event['resolution']
            if action == 'claim':
                assignee_id, assignee_name = actor['id'], actor['name']
            elif action == 'resolve':
                if assignee_id != actor['id']:
                    raise IndustrialError(403, '仅当前处理人可提交处置结果')
                resolution = note
            elif assignee_id == actor['id']:
                raise IndustrialError(403, '请由其他具有复核权限的人员复核')
            db.execute('UPDATE events SET status=?,assignee_id=?,assignee_name=?,resolution=?,version=version+1,updated_at=? WHERE id=?',
                       (transitions[action][1], assignee_id, assignee_name, resolution, self.now(), key))
            self.log(db, 'event', key, action, actor, note)
            return self.event_detail(db, key)


service = IndustrialService()
