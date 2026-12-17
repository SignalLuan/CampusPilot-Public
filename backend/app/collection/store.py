"""Durable local queue and public projection. All IDs are opaque, never file paths."""
import hashlib
import json
import re
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from app.categories import classify_primary_category
from app.collection.html import public_resource


def stamp(now):
    return now.isoformat()


def flag_value(value):
    """True only for a real true, tolerating both spellings this table has held."""
    try:
        return json.loads(value) is True
    except (TypeError, ValueError):
        return str(value).strip().strip('"').lower() == 'true'


class CollectionStore:
    def __init__(self, path, *, readonly=False):
        self.path, self.readonly = Path(path), readonly
        if not readonly:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.connect() as db:
                db.executescript('''
                CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS sources (id TEXT PRIMARY KEY, name TEXT, url TEXT, last_checked TEXT, next_check TEXT, error_code TEXT);
                CREATE TABLE IF NOT EXISTS candidates (url TEXT PRIMARY KEY, source_id TEXT, discovered TEXT, last_attempt TEXT, error_code TEXT);
                CREATE TABLE IF NOT EXISTS account_candidates (url TEXT, source_id TEXT, discovered TEXT, last_attempt TEXT, error_code TEXT, PRIMARY KEY(source_id,url));
                INSERT OR IGNORE INTO account_candidates SELECT * FROM candidates;
                CREATE TABLE IF NOT EXISTS notices (id TEXT PRIMARY KEY, url TEXT UNIQUE, source_id TEXT, title TEXT, revision INTEGER, fingerprint TEXT, status TEXT, source_text TEXT, metadata TEXT, extraction TEXT, core_passed INTEGER DEFAULT 0, error_code TEXT, first_seen TEXT, updated_at TEXT);
                CREATE TABLE IF NOT EXISTS attempts (id INTEGER PRIMARY KEY, notice_id TEXT, revision INTEGER, started_at TEXT, budget_day TEXT, status TEXT, run_directory TEXT);
                CREATE TABLE IF NOT EXISTS versions (notice_id TEXT, fingerprint TEXT, status TEXT, extraction TEXT, core_passed INTEGER, error_code TEXT, PRIMARY KEY(notice_id,fingerprint));
                INSERT OR IGNORE INTO versions(notice_id,fingerprint,status,extraction,core_passed,error_code) SELECT id,fingerprint,status,extraction,core_passed,error_code FROM notices;
                ''')
                columns={row[1] for row in db.execute('PRAGMA table_info(notices)')}
                for column in ('report_id','processing_reason'):
                    if column not in columns:db.execute(f'ALTER TABLE notices ADD COLUMN {column} TEXT')
                version_columns={row[1] for row in db.execute('PRAGMA table_info(versions)')}
                for column in ('report_id','processing_reason'):
                    if column not in version_columns:db.execute(f'ALTER TABLE versions ADD COLUMN {column} TEXT')
                db.execute('UPDATE versions SET report_id=(SELECT n.report_id FROM notices n WHERE n.id=versions.notice_id AND n.fingerprint=versions.fingerprint) WHERE report_id IS NULL')

    def connect(self):
        if self.readonly:
            db = sqlite3.connect(self.path.resolve().as_uri() + '?mode=ro', uri=True, timeout=5)
        else:
            db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        return db

    def get(self, item_id):
        with self.connect() as db:
            row = db.execute('SELECT * FROM notices WHERE id=?', (item_id,)).fetchone()
            return dict(row) if row else None

    def count_items(self, *, source_ids=None):
        with self.connect() as db:
            where = ' WHERE source_id IN (' + ','.join('?' for _ in source_ids) + ')' if source_ids is not None else ''
            return db.execute('SELECT COUNT(*) FROM notices' + where, source_ids or ()).fetchone()[0]

    def list_items(self, *, source_ids=None, limit=200, offset=0):
        """Public listing: newest published date first, then newest discovery.

        Only a real calendar date in the source's published_date field is a known
        date; missing, blank and malformed values sort last instead of borrowing
        the discovery time. The window is applied after that ordering.
        """
        published = "NULLIF(TRIM(json_extract(notices.metadata,'$.published_date')),'')"
        key = ("CASE WHEN json_valid(notices.metadata) THEN CASE WHEN "
               + published + " GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' AND date(" + published + ")=" + published
               + " THEN " + published + " END END")
        with self.connect() as db:
            where=' WHERE source_id IN ('+','.join('?' for _ in source_ids)+')' if source_ids is not None else ''
            rows = db.execute('SELECT notices.*, '+key+' AS published_key FROM notices'+where
                              +' ORDER BY (published_key IS NULL), published_key DESC, first_seen DESC, id LIMIT ? OFFSET ?',
                              (*tuple(source_ids or ()), limit, offset))
            return [{k: r[k] for k in r.keys() if k != 'published_key'} for r in rows]

    def source_due(self, source, now):
        with self.connect() as db:
            row = db.execute('SELECT next_check FROM sources WHERE id=?', (source.id,)).fetchone()
            return row is None or row[0] <= stamp(now)

    def checked(self, source, now, interval, error=None):
        with self.connect() as db:
            db.execute('INSERT INTO sources VALUES (?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,url=excluded.url,last_checked=excluded.last_checked,next_check=excluded.next_check,error_code=excluded.error_code',
                       (source.id, source.name, source.list_url, stamp(now), stamp(now + timedelta(seconds=interval)), error))

    def discover(self, source, urls, now):
        with self.connect() as db:
            db.executemany('INSERT OR IGNORE INTO account_candidates(url,source_id,discovered) VALUES (?,?,?)', [(u, source.id, stamp(now)) for u in urls])

    def candidates(self, source, limit):
        with self.connect() as db:
            # Never-seen articles first; then oldest checked pages for source changes.
            rows = db.execute("SELECT c.url FROM account_candidates c WHERE c.source_id=? AND (c.error_code IS NULL OR c.error_code NOT IN ('outside_collection_window','wechat_external_unread')) ORDER BY c.last_attempt IS NOT NULL,c.last_attempt,c.discovered DESC,c.rowid LIMIT ?", (source.id, limit))
            return [r[0] for r in rows]

    def candidate_done(self, url, now, error=None, *, source_id=None):
        with self.connect() as db:
            where=' AND source_id=?' if source_id else ''
            args=(stamp(now),error,url,source_id) if source_id else (stamp(now),error,url)
            db.execute('UPDATE account_candidates SET last_attempt=?,error_code=? WHERE url=?'+where,args)

    def save_document(self, source, url, prepared, now):
        item_id = hashlib.sha256(url.encode()).hexdigest()[:32]
        fingerprint = hashlib.sha256(prepared['text'].encode()).hexdigest()
        historical=prepared['metadata'].get('initial_follow_backfill') is True
        initial_status='needs_review' if historical else 'queued'
        initial_reason='historical_backfill_text_only' if historical else None
        with self.connect() as db:
            row = db.execute('SELECT fingerprint,revision,metadata FROM notices WHERE id=?', (item_id,)).fetchone()
            if row and row['fingerprint'] == fingerprint:
                preserved=json.loads(row['metadata'])
                preserved.update({k:prepared['metadata'][k] for k in ('publisher','channel') if k in prepared['metadata']})
                db.execute('UPDATE notices SET source_id=?,metadata=? WHERE id=?',(source.id,json.dumps(preserved,ensure_ascii=False),item_id))
                db.commit()
                return self.get(item_id)
            revision = row['revision'] + 1 if row else 1
            previous = db.execute('SELECT * FROM versions WHERE notice_id=? AND fingerprint=?',(item_id,fingerprint)).fetchone()
            db.execute('''INSERT INTO notices (id,url,source_id,title,revision,fingerprint,status,source_text,metadata,first_seen,updated_at,processing_reason)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET source_id=excluded.source_id,title=excluded.title,revision=excluded.revision,fingerprint=excluded.fingerprint,status=excluded.status,source_text=excluded.source_text,metadata=excluded.metadata,extraction=NULL,core_passed=0,error_code=NULL,report_id=NULL,processing_reason=excluded.processing_reason,updated_at=excluded.updated_at''',
                       (item_id, url, source.id, prepared['metadata']['original_title'], revision, fingerprint, initial_status, prepared['text'], json.dumps(prepared['metadata'], ensure_ascii=False), stamp(now), stamp(now),initial_reason))
            if previous:
                db.execute('UPDATE notices SET status=?,extraction=?,core_passed=?,error_code=?,report_id=?,processing_reason=? WHERE id=?',(previous['status'],previous['extraction'],previous['core_passed'],previous['error_code'],previous['report_id'],previous['processing_reason'],item_id))
            else:
                db.execute('INSERT INTO versions(notice_id,fingerprint,status,extraction,core_passed,error_code,processing_reason) VALUES (?,?,?,NULL,0,NULL,?)',(item_id,fingerprint,initial_status,initial_reason))
        return self.get(item_id)

    def attach_report(self,item_id,report_id,fingerprint):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT report_id FROM versions WHERE notice_id=? AND fingerprint=?',(item_id,fingerprint)).fetchone()
            if row and row[0]:return row[0]
            db.execute("UPDATE versions SET report_id=?,status='queued',processing_reason='已进入统一报告队列' WHERE notice_id=? AND fingerprint=?",(report_id,item_id,fingerprint))
            db.execute("UPDATE notices SET report_id=?,status='queued',processing_reason='已进入统一报告队列' WHERE id=? AND fingerprint=?",(report_id,item_id,fingerprint))
            return report_id

    def report_state(self,item_id,status,reason=None,*,fingerprint=None):
        with self.connect() as db:
            if fingerprint is None:
                row=db.execute('SELECT fingerprint FROM notices WHERE id=?',(item_id,)).fetchone()
                fingerprint=row[0] if row else None
            db.execute('UPDATE notices SET status=?,processing_reason=? WHERE id=? AND fingerprint=?',(status,reason,item_id,fingerprint))
            db.execute('UPDATE versions SET status=?,processing_reason=? WHERE notice_id=? AND fingerprint=?',(status,reason,item_id,fingerprint))

    def rebind_report(self,item_id,expected_report_id,expected_fingerprint,new_report_id):
        """Swap one exact failed association for a new report, or report why it cannot.

        The caller supplies what it observed; nothing here searches by URL, so a changed
        version or a different link can never be adopted by accident.
        """
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            notice=db.execute('SELECT report_id,fingerprint,status FROM notices WHERE id=?',(item_id,)).fetchone()
            if notice is None:return 'not_found'
            if notice['fingerprint']!=expected_fingerprint:return 'version_changed'
            if notice['report_id']!=expected_report_id:return 'link_changed'
            version=db.execute('SELECT report_id,status FROM versions WHERE notice_id=? AND fingerprint=?',(item_id,expected_fingerprint)).fetchone()
            if version is None or version['report_id']!=expected_report_id:return 'link_changed'
            if notice['status'] not in ('failed','interrupted') or version['status'] not in ('failed','interrupted'):
                return 'not_retryable'
            reason='已按明确重试重建报告；原报告与原文保留'
            db.execute('UPDATE versions SET report_id=?,status=?,processing_reason=? WHERE notice_id=? AND fingerprint=? AND report_id=?',
                       (new_report_id,'queued',reason,item_id,expected_fingerprint,expected_report_id))
            db.execute('UPDATE notices SET report_id=?,status=?,processing_reason=? WHERE id=? AND fingerprint=? AND report_id=?',
                       (new_report_id,'queued',reason,item_id,expected_fingerprint,expected_report_id))
            return new_report_id

    def report_link(self,report_id):
        with self.connect() as db:
            row=db.execute('SELECT notice_id,fingerprint FROM versions WHERE report_id=?',(report_id,)).fetchone()
            return tuple(row) if row else None

    def pending_reports(self,source_ids):
        with self.connect() as db:
            return [dict(row) for row in db.execute("SELECT * FROM notices WHERE source_id IN ("+','.join('?' for _ in source_ids)+") AND report_id IS NULL AND status IN ('queued','validated','needs_review') ORDER BY first_seen,rowid",source_ids)]

    def reserve_attempt(self, now, *, daily_limit, source_ids=None):
        day = now.astimezone(ZoneInfo('Asia/Shanghai')).date().isoformat()
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            paused = db.execute("SELECT value FROM meta WHERE key='paid_paused'").fetchone()
            if paused and flag_value(paused[0]):
                return None
            if db.execute('SELECT count(*) FROM attempts WHERE budget_day=?', (day,)).fetchone()[0] >= daily_limit:
                return None
            where=' AND source_id IN ('+','.join('?' for _ in source_ids)+')' if source_ids else ''
            row = db.execute("SELECT * FROM notices WHERE status='queued'"+where+" ORDER BY first_seen, rowid LIMIT 1",source_ids or ()).fetchone()
            if not row:
                return None
            db.execute("UPDATE notices SET status='extracting' WHERE id=?", (row['id'],))
            db.execute("UPDATE versions SET status='extracting' WHERE notice_id=? AND fingerprint=?",(row['id'],row['fingerprint']))
            db.execute('INSERT INTO attempts(notice_id,revision,started_at,budget_day,status) VALUES(?,?,?,?,?)', (row['id'], row['revision'], stamp(now), day, 'extracting'))
            return dict(row)

    def recover_interrupted(self, now):
        with self.connect() as db:
            db.execute("UPDATE notices SET status='interrupted',error_code='interrupted',updated_at=? WHERE status='extracting' AND report_id IS NULL", (stamp(now),))
            db.execute("UPDATE attempts SET status='interrupted' WHERE status='extracting'")
            db.execute("UPDATE versions SET status='interrupted',error_code='interrupted' WHERE status='extracting' AND report_id IS NULL")

    def finish_attempt(self, item_id, result, now):
        status = result.get('status')
        if status not in {'validated', 'needs_review', 'failed', 'interrupted'}:
            status = 'failed'
        error = result.get('error_code')
        if error is not None and not re.fullmatch(r'[a-z_]{1,80}', str(error)):
            error = 'extraction_failed'
        with self.connect() as db:
            db.execute('UPDATE notices SET status=?,extraction=?,core_passed=?,error_code=?,updated_at=? WHERE id=?', (status, json.dumps(result.get('extraction'), ensure_ascii=False), bool(result.get('core_passed')), error, stamp(now), item_id))
            db.execute("UPDATE attempts SET status=?,run_directory=? WHERE notice_id=? AND status='extracting'", (status, result.get('run_directory'), item_id))
            db.execute('UPDATE versions SET status=?,extraction=?,core_passed=?,error_code=? WHERE notice_id=? AND fingerprint=(SELECT fingerprint FROM notices WHERE id=?)',(status,json.dumps(result.get('extraction'),ensure_ascii=False),bool(result.get('core_passed')),error,item_id,item_id))
            if result.get('pause'):
                db.execute("INSERT OR REPLACE INTO meta VALUES ('paid_paused','true')")

    def set_meta(self, key, value):
        with self.connect() as db:
            db.execute('INSERT OR REPLACE INTO meta VALUES (?,?)', (key, json.dumps(value)))

    def paid_due(self, now):
        with self.connect() as db:
            row = db.execute("SELECT value FROM meta WHERE key='next_extraction'").fetchone()
            return row is None or json.loads(row[0]) <= stamp(now)

    def apply_interval(self, interval, now):
        with self.connect() as db:
            row=db.execute("SELECT value FROM meta WHERE key='interval_seconds'").fetchone()
            previous=json.loads(row[0]) if row else 21600
            if previous!=interval:
                for source in db.execute('SELECT id,last_checked,next_check FROM sources').fetchall():
                    due=datetime.fromisoformat(source['last_checked'])+timedelta(seconds=interval)
                    if due.isoformat()<source['next_check']:db.execute('UPDATE sources SET next_check=? WHERE id=?',(due.isoformat(),source['id']))
                paid=db.execute("SELECT value FROM meta WHERE key='next_extraction'").fetchone()
                if paid:
                    due=datetime.fromisoformat(json.loads(paid[0]))-timedelta(seconds=previous)+timedelta(seconds=interval)
                    db.execute("UPDATE meta SET value=? WHERE key='next_extraction'",(json.dumps(due.isoformat()),))
            db.execute("INSERT OR REPLACE INTO meta VALUES ('interval_seconds',?)",(json.dumps(interval),))

    def meta_flag(self,key):
        """Read one boolean flag from one row.

        Reading a single row keeps an unrelated malformed meta row from breaking the
        queue, and tolerates the two shapes this key has been written in.
        """
        with self.connect() as db:
            row = db.execute('SELECT value FROM meta WHERE key=?', (key,)).fetchone()
        if not row:
            return False
        return flag_value(row[0])

    def paid_paused(self):
        """Read only the pause flag, so an unrelated malformed meta row cannot block a retry."""
        return self.meta_flag('paid_paused')

    def live_enabled(self):
        return self.meta_flag('live_enabled')

    def state(self, *, source_ids=None):
        with self.connect() as db:
            # One malformed row is skipped, not fatal: the public listing and the
            # background loop must keep working while an operator cleans up meta.
            meta = {}
            for key, value in db.execute('SELECT * FROM meta'):
                try:
                    meta[key] = json.loads(value)
                except (TypeError, ValueError):
                    continue
            sources = [dict(r) for r in db.execute('SELECT * FROM sources ORDER BY id')]
            where=' AND source_id IN ('+','.join('?' for _ in source_ids)+')' if source_ids else ''
            failures="error_code IS NOT NULL AND error_code NOT IN ('account_mismatch','outside_collection_window')"
            failed = db.execute('SELECT count(*) FROM account_candidates WHERE '+failures+where,source_ids or ()).fetchone()[0]
            skipped = db.execute("SELECT count(*) FROM account_candidates WHERE error_code='outside_collection_window'"+where,source_ids or ()).fetchone()[0]
            for source in sources:
                source['article_count']=db.execute('SELECT count(*) FROM notices WHERE source_id=?',(source['id'],)).fetchone()[0]
                source['failed_candidates']=db.execute('SELECT count(*) FROM account_candidates WHERE '+failures+' AND source_id=?',(source['id'],)).fetchone()[0]
                source['skipped_candidates']=db.execute("SELECT count(*) FROM account_candidates WHERE error_code='outside_collection_window' AND source_id=?",(source['id'],)).fetchone()[0]
                source['failed_articles']=[dict(r) for r in db.execute('SELECT url,error_code FROM account_candidates WHERE '+failures+' AND source_id=? ORDER BY last_attempt DESC LIMIT 5',(source['id'],))]
            pending = db.execute('SELECT count(*) FROM account_candidates WHERE last_attempt IS NULL'+where,source_ids or ()).fetchone()[0]
        return {'paid_paused': meta.get('paid_paused', False), 'heartbeat': meta.get('heartbeat'), 'live_enabled': meta.get('live_enabled', False), 'watch_enabled': meta.get('watch_enabled', False), 'sources': sources, 'unread_candidates': pending, 'failed_candidates': failed, 'skipped_candidates': skipped}

    def public_item(self, item_id, *, detail=False):
        row = self.get(item_id)
        if not row:
            return None
        metadata = json.loads(row['metadata'])
        extraction = json.loads(row['extraction']) if row['core_passed'] and row['extraction'] else {}
        extraction = extraction or {}
        result = {k: row[k] for k in ['id', 'url', 'title', 'status', 'revision', 'first_seen', 'updated_at']}
        result.update({'publisher': metadata['publisher'], 'published_date': metadata.get('published_date'), 'body_text_available':metadata.get('body_text_available'), 'location': extraction.get('location'),
                       'core_passed': bool(row['core_passed']), 'human_review_status': 'pending',
                       # Derived from the saved text at read time; nothing is written back.
                       'primary_category': classify_primary_category(title=row['title'] or '', text=row['source_text'] or '').value,
                       'unread_resources': [{'url': public_resource(r.get('url'))} for r in metadata.get('unread_resources', [])],
                       'deadlines': [d for d in extraction.get('deadlines', []) if d.get('kind') in {'application_registration','application_materials_submission'}], 'event_period': extraction.get('event_period'),
                       'coverage': 'web_body_only'})
        if detail:
            result['source_text'] = row['source_text']
            result['eligibility'] = extraction.get('eligibility', [])
            result['review_notes'] = []
        return result
