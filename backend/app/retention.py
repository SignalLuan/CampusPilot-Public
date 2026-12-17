"""API-owned retention of old collected notices, with all-account protection.

Construction and preview never create storage. The owning API must pass its
actual coordinator: a second ImportService cannot safely reclaim its capacity.
Eligibility requires a valid publication date at least two Shanghai calendar
months old. Unknown publication dates and naive ingestion routing are retained.
Attempts and external model spend ledgers are never removed. Files are renamed
beside their original
location before commit; durable SQLite operations allow rollback/recovery after
a crash. No run is enabled without a readable all-account favorites database.
"""
from __future__ import annotations

import calendar
import json
import re
import sqlite3
import threading
import uuid
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo


_ID = re.compile(r'[0-9a-f]{32}')
_FP = re.compile(r'[0-9a-f]{64}')
_BUSY = {'queued', 'running', 'processing', 'extracting', 'pending'}
_TZ = ZoneInfo('Asia/Shanghai')


def _url_key(value):
    parsed = urlsplit(value)
    # Match discovery.ts articleIdentity: protocol/fragment/default ports do not
    # distinguish reference and collected copies. Used only to protect data.
    host = (parsed.hostname or '').lower()
    if ':' in host:host = '[' + host + ']'
    port = parsed.port
    if port is not None and (parsed.scheme,port) not in {('http',80),('https',443)}:
        host += ':' + str(port)
    return host + parsed.path.rstrip('/') + ('?' + parsed.query if parsed.query else '')


def _safe(path):
    """Reject every existing reparse/link ancestor before any filesystem action."""
    path = Path(path).absolute()
    for component in (path, *path.parents):
        if component.is_symlink() or getattr(component, 'is_junction', lambda: False)():
            raise ValueError('unsafe_path')
        if component.exists() and getattr(component.lstat(), 'st_file_attributes', 0) & 0x400:
            raise ValueError('unsafe_path')
    return path


def _tree(path):
    """List a bounded tree without traversing links; never use arbitrary rmtree."""
    path = _safe(path)
    if not path.exists():
        return []
    result, pending = [], [path]
    while pending:
        node = _safe(pending.pop())
        if not node.is_file() and not node.is_dir():
            raise ValueError('unsafe_path')
        result.append(node)
        if len(result) > 10000:
            raise ValueError('snapshot_too_large')
        if node.is_dir():
            pending.extend(node.iterdir())
    return result


def _purge(path):
    nodes = _tree(path)
    count = 0
    for node in reversed(nodes):
        _safe(node)
        if node.is_dir():
            node.rmdir()
        else:
            node.unlink()
            count += 1
    return count


def _kind(original, location):
    """A journal is one regular file; a snapshot is one recognized directory."""
    if location.exists():
        journal = re.fullmatch(r'[0-9a-f]{32}\.json',original.name)
        if (journal and not location.is_file()) or (not journal and not location.is_dir()):
            raise ValueError('unsafe_path')


class RetentionService:
    def __init__(self, coordinator, favorites_db, *, aliases_provider=None, clock=None, protected_before=None):
        self.coordinator = coordinator
        self.favorites_db = Path(favorites_db) if favorites_db is not None else None
        self.aliases_provider = aliases_provider
        self.clock = clock or (lambda: datetime.now(_TZ))
        if protected_before is not None and (not isinstance(protected_before,datetime) or protected_before.tzinfo is None):
            raise ValueError('invalid_protected_before')
        self.protected_before = protected_before
        self.stop_event = threading.Event()
        self.thread = None
        self.last_result = None

    def _cutoff(self):
        now = self.clock()
        if not isinstance(now, datetime) or now.tzinfo is None:
            raise ValueError('invalid_clock')
        now = now.astimezone(_TZ)
        month = now.year * 12 + now.month - 1 - 2
        year, zero_month = divmod(month, 12)
        return now.replace(year=year, month=zero_month + 1,
                           day=min(now.day, calendar.monthrange(year, zero_month + 1)[1]))

    def _connect(self, *, write=False):
        # A read-only preview must not invoke ReportCoordinator.store when it
        # would lazily initialize a previously nonexistent collection database.
        store = getattr(self.coordinator,'_store',None) or vars(self.coordinator).get('store')
        store_path = _safe(store.path if store is not None else self.coordinator.database)
        favorites = _safe(self.favorites_db)
        if not favorites.is_file() or not store_path.is_file():
            raise ValueError('favorites_unavailable')
        mode = 'rw' if write else 'ro'
        db = sqlite3.connect(store_path.as_uri() + '?mode=' + mode, uri=True, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            db.execute('ATTACH DATABASE ? AS retention_favorites', (favorites.as_uri() + '?mode=' + mode,))
            # SQLite super-journal atomicity across attached files requires
            # rollback journaling. Refuse WAL/OFF rather than silently weaken
            # the durable retired-favorite marker guarantee after a crash.
            for schema in ('main','retention_favorites'):
                if db.execute(f'PRAGMA {schema}.journal_mode').fetchone()[0].lower() not in {'delete','persist','truncate'}:
                    raise ValueError('unsafe_journal_mode')
            if write:
                db.execute('PRAGMA main.secure_delete=ON')
            # Validate both the table shape and integrity; never silently accept a
            # damaged/missing favorites relation as an empty set.
            if db.execute('PRAGMA retention_favorites.quick_check').fetchone()[0] != 'ok':
                raise ValueError('favorites_unavailable')
            columns = {r[1] for r in db.execute('PRAGMA retention_favorites.table_info(favorites)')}
            if not {'user_id', 'article_key', 'position'} <= columns:
                raise ValueError('favorites_unavailable')
            return db
        except Exception:
            db.close()
            raise

    def _aliases(self):
        aliases = self.aliases_provider() if self.aliases_provider else {}
        if not isinstance(aliases, dict):
            raise ValueError('aliases_unavailable')
        for url, keys in aliases.items():
            if not isinstance(url, str) or isinstance(keys, str) or not isinstance(keys, (set, tuple, list, frozenset)) or any(not isinstance(key, str) for key in keys):
                raise ValueError('aliases_unavailable')
        return aliases

    def _paths(self, row, fingerprints, report_ids):
        ident = row['id']
        if not isinstance(ident, str) or not _ID.fullmatch(ident):
            raise ValueError('unsafe_path')
        provider = getattr(self.coordinator, 'snapshot_root_provider', None)
        root = provider(row) if provider else self.coordinator.root
        samples = _safe(Path(root) / 'data/samples')
        journals = _safe(self.coordinator.imports.root)
        paths = []
        for fp in sorted(set(fingerprints)):
            if not isinstance(fp, str) or not _FP.fullmatch(fp):
                raise ValueError('unsafe_path')
            paths.append(samples / ('AUTO_' + ident + '_' + fp[:16]))
        for rid in sorted(set(report_ids)):
            if not isinstance(rid, str) or not _ID.fullmatch(rid):
                raise ValueError('unsafe_path')
            paths.append(journals / (rid + '.json'))
        for path in paths:
            _tree(path)
            _kind(path,path)
        return paths

    def _plan(self, db, result, cutoff):
        coordinator = self.coordinator
        imports = coordinator.imports
        aliases = self._aliases()
        canonical_aliases = {}
        for url, keys in aliases.items():
            canonical_aliases.setdefault(_url_key(url),set()).update(keys)
        favorites = set()
        for favorite in db.execute('SELECT user_id,article_key,position FROM retention_favorites.favorites'):
            if not isinstance(favorite['user_id'], str) or not isinstance(favorite['article_key'], str) or not isinstance(favorite['position'], int):
                raise ValueError('favorites_unavailable')
            key = favorite['article_key']
            favorites.add(_url_key(key) if key.startswith(('http://','https://')) else key)
        rows = [dict(row) for row in db.execute('SELECT * FROM notices')]
        versions = [dict(row) for row in db.execute('SELECT * FROM versions')]
        busy_attempts = {r[0] for r in db.execute("SELECT notice_id FROM attempts WHERE status IN ('queued','running','processing','extracting','pending')")}
        busy_ids = set(imports.active) | set(coordinator.pending) | set(getattr(coordinator,'_linking',()))
        if coordinator.current:
            busy_ids.add(coordinator.current)
        with coordinator.jobs.mutex:
            busy_ids.update(job[0] for job in coordinator.jobs.queue)
        plan = []
        ledger = {}
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='retention_ingestions'").fetchone():
            ledger = dict(db.execute('SELECT id,first_seen FROM retention_ingestions'))
        result['scanned'] = len(rows)
        for row in rows:
            row['first_seen'] = ledger.get(row['id'],row['first_seen'])
            try:
                first = datetime.fromisoformat(row['first_seen'])
                if first.tzinfo is None:
                    raise ValueError('invalid_ingestion_time')
            except (TypeError, ValueError):
                result['invalid'] += 1
                continue
            try:
                metadata = json.loads(row['metadata'])
                published = metadata.get('published_date') if isinstance(metadata, dict) else None
                if not isinstance(published, str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', published):
                    raise ValueError('invalid_publication_date')
                published = date.fromisoformat(published)
            except (TypeError, ValueError):
                result['invalid'] += 1
                continue
            # Source metadata contains a calendar date, never an ingestion time.
            # The inclusive local date boundary also retains every future date.
            if published > cutoff.date():
                continue
            if self.protected_before is not None and first <= self.protected_before:
                result['protected'] += 1
                continue
            url_key = _url_key(row['url'])
            keys = {row['id'], 'notice-' + row['id'], url_key} | canonical_aliases.get(url_key,set())
            if keys & favorites:
                result['protected'] += 1
                continue
            related = [version for version in versions if version['notice_id'] == row['id']]
            report_ids = {r['report_id'] for r in related if r.get('report_id')}
            if row.get('report_id'):
                report_ids.add(row['report_id'])
            # Source URL alone never authorizes removal of a separate manual
            # import. Only version/current notice links authorize its journal.
            reports = [r for r in imports.reports.values()
                       if r.id in report_ids or _url_key(r.source_url) == url_key]
            if (row['status'] in _BUSY or row['id'] in busy_attempts
                    or any(r['status'] in _BUSY for r in related)
                    or report_ids & busy_ids or any(r.status in _BUSY for r in reports)):
                result['busy'] += 1
                continue
            shared = any(v['notice_id'] != row['id'] and v.get('report_id') in report_ids for v in versions)
            shared |= any(n['id'] != row['id'] and n.get('report_id') in report_ids for n in rows)
            if shared:
                result['protected'] += 1
                continue
            fingerprints = {v['fingerprint'] for v in related} | {row['fingerprint']}
            try:
                paths = self._paths(row, fingerprints, report_ids)
            except (OSError, ValueError, TypeError):
                result['unsafe'] += 1
                continue
            # Recovery needs routing and version identity, never the article
            # body/metadata/extraction that retention is supposed to remove.
            routing = {key: row.get(key) for key in ('id','url','source_id','fingerprint','first_seen','status','report_id','updated_at')}
            plan.append({'row': routing, 'fingerprints': sorted(fingerprints),
                         'reports': sorted(report_ids), 'paths': [str(path) for path in paths]})
        result['eligible'] = len(plan)
        return plan

    @staticmethod
    def _schema(db):
        db.execute('CREATE TABLE IF NOT EXISTS retention_tombstones(id TEXT NOT NULL,url TEXT NOT NULL,fingerprint TEXT NOT NULL,deleted_at TEXT NOT NULL,first_seen TEXT NOT NULL,PRIMARY KEY(id,fingerprint))')
        db.execute('CREATE TABLE IF NOT EXISTS retention_operations(token TEXT PRIMARY KEY,payload TEXT NOT NULL,status TEXT NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS retention_retired_snapshots(id TEXT PRIMARY KEY,payload TEXT NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS retention_ingestions(id TEXT PRIMARY KEY,first_seen TEXT)')
        db.execute('INSERT OR IGNORE INTO retention_ingestions SELECT id,first_seen FROM notices')
        db.execute('CREATE TABLE IF NOT EXISTS retention_favorites.retention_removed_articles(notice_id TEXT PRIMARY KEY,url TEXT,removed_at TEXT)')
        db.execute('''CREATE TRIGGER IF NOT EXISTS retention_ingestion_insert AFTER INSERT ON notices
                      BEGIN INSERT OR IGNORE INTO retention_ingestions VALUES(NEW.id,NEW.first_seen); END''')
        for table, predicate in (
            ('notices','id=NEW.id OR url=NEW.url'),
            ('versions','id=NEW.notice_id'),
            ('candidates','url=NEW.url'),
            ('account_candidates','url=NEW.url'),
        ):
            for event in ('INSERT','UPDATE'):
                db.execute(f'''CREATE TRIGGER IF NOT EXISTS retention_{table}_{event.lower()} BEFORE {event} ON {table}
                               WHEN EXISTS(SELECT 1 FROM retention_tombstones WHERE {predicate})
                               BEGIN SELECT RAISE(IGNORE); END''')

    def _sweep(self, db, result):
        """Reap only recognized exact directories recreated by an old in-flight fetch."""
        count = db.execute('SELECT count(*) FROM retention_retired_snapshots').fetchone()[0]
        pages = max(1,(count + 999) // 1000)
        offset = (self.clock().date().toordinal() % pages) * 1000
        scanned_roots = {}
        for saved in db.execute('SELECT payload FROM retention_retired_snapshots ORDER BY id LIMIT 1000 OFFSET ?', (offset,)):
            item = json.loads(saved['payload'])
            row = item['row']
            if not db.execute('SELECT 1 FROM retention_tombstones WHERE id=? AND url=?',(row['id'],row['url'])).fetchone():
                raise ValueError('recovery_unavailable')
            if db.execute('SELECT 1 FROM notices WHERE id=? OR url=?',(row['id'],row['url'])).fetchone():
                continue
            if any(_url_key(report.source_url) == _url_key(row['url']) for report in self.coordinator.imports.reports.values()):
                continue
            try:
                known = self._paths(row,item['fingerprints'],[])
                samples = known[0].parent
                if samples not in scanned_roots:
                    # A legacy in-flight fetch can create a previously unknown
                    # fingerprint after retirement. Match only exact auto names
                    # for retired notice IDs, with a bounded non-recursive scan.
                    entries = []
                    if samples.exists():
                        for entry in samples.iterdir():
                            entries.append(entry)
                            if len(entries) > 10000:raise ValueError('snapshot_too_large')
                    scanned_roots[samples] = entries
                pattern = re.compile('AUTO_' + row['id'] + '_[0-9a-f]{16}')
                for path in scanned_roots[samples]:
                    if pattern.fullmatch(path.name):
                        if not _safe(path).is_dir():raise ValueError('unsafe_path')
                        result['files_deleted'] += _purge(path)
            except (OSError,ValueError,TypeError):
                result['unsafe'] += 1

    def _recover(self, db):
        """Prepared means restore; committed means remove only our staged files."""
        for operation in db.execute('SELECT * FROM retention_operations').fetchall():
            token = operation['token']
            if not _ID.fullmatch(token) or operation['status'] not in {'prepared', 'committed'}:
                raise ValueError('recovery_unavailable')
            item = json.loads(operation['payload'])
            paths = self._paths(item['row'], item['fingerprints'], item['reports'])
            if [str(path) for path in paths] != item['paths']:
                raise ValueError('recovery_unavailable')
            if operation['status'] == 'prepared':
                row = db.execute('SELECT url,fingerprint FROM notices WHERE id=?',(item['row']['id'],)).fetchone()
                if row is None or (row['url'],row['fingerprint']) != (item['row']['url'],item['row']['fingerprint']):
                    raise ValueError('recovery_unavailable')
            for path in paths:
                staged = _safe(path.with_name('.retention-' + token + '-' + path.name))
                if staged.exists():
                    _kind(path,staged)
                    if operation['status'] == 'committed':
                        _purge(staged)
                    elif not path.exists():
                        staged.rename(path)
                    else:
                        raise ValueError('recovery_conflict')
            if operation['status'] == 'committed':
                self._forget(item['reports'])
            else:
                # A new owner may have loaded its journal cache while these files
                # still had staged names. Restore only the affected entries.
                from app.importing.models import ImportReport
                from app.importing.service import MAX_REPORT_BYTES
                imports = self.coordinator.imports
                for rid in item['reports']:
                    path = _safe(imports.root / (rid + '.json'))
                    if rid not in imports.reports:
                        size = path.stat().st_size
                        if size > MAX_REPORT_BYTES:raise ValueError('recovery_unavailable')
                        report = ImportReport.model_validate_json(path.read_text(encoding='utf-8'))
                        if report.id != rid:raise ValueError('recovery_unavailable')
                        imports.reports[rid] = report
                        imports._sizes[rid] = size
                        imports._next_sequence = max(imports._next_sequence,(report.created_seq or 0)+1)
            db.execute('DELETE FROM retention_operations WHERE token=?',(token,))
        db.commit()

    def _forget(self, report_ids):
        imports = self.coordinator.imports
        for rid in report_ids:
            imports.reports.pop(rid, None)
            imports._sizes.pop(rid, None)
        # Startup capacity may represent journals that were never loaded. Clear
        # the flag only after validating a complete bounded fresh disk scan.
        from app.importing.service import MAX_JOURNAL_BYTES, MAX_REPORTS
        entries = list(imports.root.iterdir()) if imports.root.exists() else []
        sizes = [p.stat().st_size for p in entries if re.fullmatch(r'[0-9a-f]{32}\.json',p.name) and not p.is_symlink()]
        if len(entries) <= MAX_REPORTS * 3 and len(sizes) < MAX_REPORTS and sum(sizes) < MAX_JOURNAL_BYTES:
            imports._startup_capacity = False

    def _execute(self, write, schema_only=False):
        result = dict(enabled=False, reason=None, cutoff=None, scanned=0, eligible=0,
                      deleted=0, protected=0, busy=0, invalid=0, unsafe=0,
                      reports_deleted=0, files_deleted=0)
        if self.favorites_db is None:
            result['reason'] = 'favorites_unknown'
            return result
        db = None
        try:
            cutoff = self._cutoff()
            result['cutoff'] = cutoff.isoformat()
            # Same lock order as coordinator retries; never run a separate worker
            # with a second ImportService cache.
            with self.coordinator.lock, self.coordinator.imports.lock:
                db = self._connect(write=write)
                if write:
                    db.execute('BEGIN IMMEDIATE')
                    self._schema(db)
                    db.commit()
                    self._recover(db)
                if schema_only:
                    result['enabled'] = True
                    return result
                db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
                if write:
                    self._sweep(db,result)
                plan = self._plan(db, result, cutoff)
                result['enabled'] = True
                if not write:
                    db.rollback()
                    return result
                # Prepare a durable recovery operation before moving any file.
                # Reacquire both database write locks and recheck favorites/work
                # after that small preparation commit, before staging/deletion.
                db.rollback()
                for item in plan:
                    token = uuid.uuid4().hex
                    db.execute('INSERT INTO retention_operations VALUES(?,?,?)',
                               (token,json.dumps(item),'prepared'))
                    db.commit()
                    db.execute('BEGIN IMMEDIATE')
                    check = dict(result, scanned=0, eligible=0, protected=0, busy=0, invalid=0, unsafe=0)
                    fresh = self._plan(db,check,cutoff)
                    current = next((value for value in fresh if value['row']['id'] == item['row']['id']),None)
                    if current != item:
                        db.rollback()
                        db.execute('DELETE FROM retention_operations WHERE token=?',(token,))
                        db.commit()
                        continue
                    for path_string in item['paths']:
                        path = _safe(Path(path_string))
                        _tree(path)
                        if path.exists():
                            staged = _safe(path.with_name('.retention-' + token + '-' + path.name))
                            if staged.exists():
                                raise ValueError('recovery_conflict')
                            path.rename(staged)
                    row = item['row']
                    for fingerprint in item['fingerprints']:
                        db.execute('INSERT OR IGNORE INTO retention_tombstones VALUES(?,?,?,?,?)',
                                   (row['id'],row['url'],fingerprint,self.clock().isoformat(),row['first_seen']))
                    db.execute('INSERT OR REPLACE INTO retention_retired_snapshots VALUES(?,?)',(row['id'],json.dumps(item)))
                    db.execute('INSERT OR IGNORE INTO retention_favorites.retention_removed_articles VALUES(?,?,?)',
                               (row['id'],row['url'],self.clock().isoformat()))
                    db.execute('DELETE FROM versions WHERE notice_id=?',(row['id'],))
                    db.execute('DELETE FROM notices WHERE id=?',(row['id'],))
                    db.execute('DELETE FROM candidates WHERE url=?',(row['url'],))
                    db.execute('DELETE FROM account_candidates WHERE url=?',(row['url'],))
                    db.execute("UPDATE retention_operations SET status='committed' WHERE token=?",(token,))
                    db.commit()
                    self._forget(item['reports'])
                    result['deleted'] += 1
                    result['reports_deleted'] += len(item['reports'])
                    for path_string in item['paths']:
                        path = Path(path_string)
                        staged = path.with_name('.retention-' + token + '-' + path.name)
                        _kind(path,staged)
                        result['files_deleted'] += _purge(staged)
                    db.execute('DELETE FROM retention_operations WHERE token=?',(token,))
                    db.commit()
                return result
        except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
            if db is not None:
                db.rollback()
                if write:
                    try:
                        self._recover(db)
                    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
                        pass  # Durable operation remains for the next safe run.
            result['enabled'] = False
            result['reason'] = 'retention_unavailable'
            return result
        finally:
            if db is not None:
                db.close()

    def preview(self):
        """Read-only count of eligibility; never initialize or repair storage."""
        with self.coordinator.lock, self.coordinator.imports.lock:
            return self._execute(False)

    def ensure_schema(self):
        """Explicitly install durable old-writer guards without deleting notices."""
        with self.coordinator.lock, self.coordinator.imports.lock:
            return self._execute(True, schema_only=True)

    def run_once(self):
        """Delete eligible notices, rechecking all accounts inside the commit lock."""
        with self.coordinator.lock, self.coordinator.imports.lock:
            self.last_result = self._execute(True)
            return self.last_result

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self.stop_event.clear()

        def daily():
            while not self.stop_event.is_set():
                self.run_once()
                self.stop_event.wait(24 * 60 * 60)

        self.thread = threading.Thread(target=daily, name='campuspilot-retention', daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=15)
