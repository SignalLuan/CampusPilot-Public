"""Private matching state; optional AI assessment is a separate background step."""
import hashlib
import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .matching import FIELDS, RULE_VERSION, match_article
from .initial_rating import basic_rating
from app.categories import classify_primary_category


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def validate_profile(value):
    if not isinstance(value, dict) or not set(FIELDS)<=set(value) or set(value)-set(FIELDS)-{'evaluation'}:
        raise ValueError('invalid_profile')
    if any(not isinstance(value[k], str) or len(value[k]) > 2000 for k in FIELDS):
        raise ValueError('invalid_profile')
    result={k: value[k].strip() for k in FIELDS}
    if 'evaluation' in value:
        from .scoring import validate_evaluation
        result['evaluation']=validate_evaluation(value['evaluation'])
    return result


class PersonalService:
    def __init__(self, path, documents, *, interval=5,scorer=None):
        self.path, self.documents, self.interval = Path(path), documents, interval
        self.stopped = threading.Event()
        self.scan_lock = threading.RLock()
        self.thread = None
        from .assessment_queue import AssessmentQueue
        self.assessments=AssessmentQueue(self,scorer) if scorer else None

    def check_path(self):
        for path in (self.path, *self.path.parents):
            if path.is_symlink() or path.is_junction():
                raise ValueError('path_not_allowed')

    def connect(self, *, readonly=False):
        self.check_path()
        if readonly:
            db = sqlite3.connect(self.path.resolve().as_uri()+'?mode=ro', uri=True, timeout=5)
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            db = sqlite3.connect(self.path, timeout=5)
            db.execute('PRAGMA secure_delete=ON')
        db.row_factory = sqlite3.Row
        return db

    def initialize(self):
        with self.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS profile (id INTEGER PRIMARY KEY CHECK(id=1), version TEXT, data TEXT, updated_at TEXT);
                CREATE TABLE IF NOT EXISTS matches (key TEXT PRIMARY KEY, version TEXT, fingerprint TEXT, rules TEXT, data TEXT);
                CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT);
                CREATE TABLE IF NOT EXISTS direction_ratings(cache_key TEXT PRIMARY KEY,data TEXT NOT NULL,state TEXT NOT NULL,attempt_id TEXT);
            ''')
            if 'attempt_id' not in {row[1] for row in db.execute('PRAGMA table_info(direction_ratings)')}:
                db.execute('ALTER TABLE direction_ratings ADD COLUMN attempt_id TEXT')

    def get(self):
        self.check_path()
        empty = dict(profile=None, version=None, matches=[], last_scan=None, error=None)
        if not self.path.exists():
            return empty
        with self.connect(readonly=True) as db:
            db.execute('BEGIN')
            row = db.execute('SELECT * FROM profile WHERE id=1').fetchone()
            if not row:
                return empty
            state = dict(db.execute('SELECT key,value FROM state'))
            rows = db.execute('SELECT data FROM matches WHERE version=? AND rules=? ORDER BY key', (row['version'], RULE_VERSION))
            return dict(profile=json.loads(row['data']), version=row['version'],
                        matches=[json.loads(r[0]) for r in rows], last_scan=state.get('last_scan'), error=state.get('error'))

    def save(self, value):
        with self.scan_lock:return self._save_profile(value)

    def _save_profile(self,value):
        value = validate_profile(value)
        self.initialize()
        with self.connect() as db:
            previous=db.execute('SELECT data FROM profile WHERE id=1').fetchone()
            from .assessment_queue import context
            if previous and context(json.loads(previous[0]))!=context(value):
                db.execute('DELETE FROM direction_ratings')
            db.execute('INSERT OR REPLACE INTO profile VALUES (1,?,?,?)', (uuid.uuid4().hex, json.dumps(value, ensure_ascii=False), timestamp()))
            db.execute('DELETE FROM matches')
            db.execute('DELETE FROM state')
        self.scan()
        return self.get()

    def delete(self):
        with self.scan_lock:return self._delete_profile()

    def _delete_profile(self):
        self.check_path()
        if self.path.exists():
            self.initialize()
            with self.connect() as db:
                db.execute('DELETE FROM profile')
                db.execute('DELETE FROM matches')
                db.execute('DELETE FROM state')
                db.execute('DELETE FROM direction_ratings')
        return self.get()

    def invalidate_matches(self):
        with self.scan_lock:return self._invalidate_matches()

    def _invalidate_matches(self):
        """Keep the owner's profile, discard results invalidated by changed follows."""
        self.check_path()
        if self.path.exists():
            with self.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                db.execute('UPDATE profile SET version=? WHERE id=1',(uuid.uuid4().hex,))
                db.execute('DELETE FROM matches')
                db.execute('DELETE FROM state')

    def scan(self):
        with self.scan_lock:
            self._scan()

    def evaluate_pending(self):
        return self.assessments.run_once() if self.assessments else 0

    def _scan(self):
        snapshot = self.get()
        if snapshot['profile'] is None:
            return
        version = snapshot['version']
        try:
            documents = self.documents()
            old = {m['key']: m for m in snapshot['matches']}
            results = []
            if self.assessments:
                self.initialize()
                placeholder=self.assessments.placeholder(snapshot['profile'])
            for document in documents:
                fingerprint = hashlib.sha256(json.dumps(document, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
                result = old.get(document['key'])
                if result is None or result['fingerprint'] != fingerprint or 'primary_category' not in result:
                    result = dict(key=document['key'], title=document['title'], url=document['url'], href=document['href'],
                                  primary_category=classify_primary_category(title=document['title'],text=document['text']).value,
                                  fingerprint=fingerprint, **match_article(snapshot['profile'], document['title'], document['text']))
                if self.assessments:
                    with self.connect() as cache:
                        self.assessments.recover(cache)
                        ai_rating=self.assessments.attach(cache,snapshot['profile'],document,placeholder)
                    result={**result,'rating':basic_rating(snapshot['profile'],document,ai_rating)}
                else:
                    result={**result,'rating':basic_rating(snapshot['profile'],document)}
                results.append(result)
            with self.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                row = db.execute('SELECT version FROM profile WHERE id=1').fetchone()
                # CAS prevents an old scan writing into a changed/deleted profile.
                if not row or row[0] != version:
                    return
                if self.assessments:
                    valid_keys={self.assessments.key(snapshot['profile'],document) for document in documents}
                    expired=[(r[0],) for r in db.execute('SELECT cache_key FROM direction_ratings') if r[0] not in valid_keys]
                    db.executemany('DELETE FROM direction_ratings WHERE cache_key=?',expired)
                db.execute('DELETE FROM matches')
                db.executemany('INSERT INTO matches VALUES (?,?,?,?,?)', [(r['key'], version, r['fingerprint'], RULE_VERSION, json.dumps(r, ensure_ascii=False)) for r in results])
                db.execute("INSERT OR REPLACE INTO state VALUES ('last_scan',?)", (timestamp(),))
                db.execute("DELETE FROM state WHERE key='error'")
        except Exception:
            with self.connect() as db:
                row = db.execute('SELECT version FROM profile WHERE id=1').fetchone()
                if row and row[0] == version:
                    db.execute("INSERT OR REPLACE INTO state VALUES ('error','scan_unavailable')")

    def _run(self):
        while not self.stopped.is_set():
            try:
                self.scan()
            except (OSError, ValueError, sqlite3.Error):
                pass  # No personal content or exception text in process logs.
            self.stopped.wait(self.interval)

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self.stopped.clear()
        self.thread = threading.Thread(target=self._run, name='personal-matcher', daemon=True)
        self.thread.start()

    def stop(self):
        self.stopped.set()
        if self.thread:
            self.thread.join(timeout=10)
