"""Server-only request accounting; one reservation per report, shared across users."""
from contextlib import contextmanager,nullcontext
from datetime import datetime,timezone
from pathlib import Path
import re
import sqlite3
from zoneinfo import ZoneInfo


class BudgetRefused(Exception):
    def __init__(self,code):self.code=code;super().__init__(code)


def parse_daily_limit(value):
    if value is None or isinstance(value,str) and value.strip().lower()=='unlimited':return None
    if isinstance(value,str):
        try:value=int(value)
        except ValueError:raise ValueError('invalid_model_limit') from None
    if type(value) is not int or not 0<=value<=1000:raise ValueError('invalid_model_limit')
    return value


class ModelBudget:
    refusal_error = BudgetRefused

    def __init__(self,path,*,limit=6,clock=None):
        if limit is not None and (type(limit) is not int or not 0<=limit<=1000):raise ValueError('invalid_model_limit')
        self.path=Path(path);self.limit=limit;self.clock=clock or (lambda:datetime.now(timezone.utc))
        # Every process using this ledger must agree before it can start workers.
        with self.connect():pass

    @contextmanager
    def connect(self):
        for p in (self.path,*self.path.parents):
            if p.is_symlink() or p.is_junction():raise ValueError('path_not_allowed')
        self.path.parent.mkdir(parents=True,exist_ok=True)
        db=sqlite3.connect(self.path,timeout=10)
        try:
            db.execute('CREATE TABLE IF NOT EXISTS model_calls(report_id TEXT PRIMARY KEY,budget_day TEXT NOT NULL,status TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS model_budget_policy(name TEXT PRIMARY KEY,value INTEGER NOT NULL)')
            db.execute('BEGIN IMMEDIATE')
            policy=-1 if self.limit is None else self.limit
            db.execute("INSERT OR IGNORE INTO model_budget_policy VALUES('daily_limit',?)",(policy,))
            stored=db.execute("SELECT value FROM model_budget_policy WHERE name='daily_limit'").fetchone()[0]
            if stored!=policy:raise ValueError('model_budget_policy_mismatch')
            db.commit()
            with db:yield db
        finally:db.close()

    def day(self):return self.clock().astimezone(ZoneInfo('Asia/Shanghai')).date().isoformat()

    def stats(self):
        day=self.day()
        with self.connect() as db:used=db.execute('SELECT count(*) FROM model_calls WHERE budget_day=?',(day,)).fetchone()[0]
        return {'day':day,'limit':self.limit,'used':used,'remaining':None if self.limit is None else max(0,self.limit-used)}

    def available(self):
        remaining=self.stats()['remaining']
        return remaining is None or remaining>0

    @contextmanager
    def work_slot(self):
        """Serialize jobs before they mutate report state or consume requests."""
        from app.collection.worker import exclusive_worker
        try:
            with exclusive_worker(self.path.with_suffix('.schedule.lock')):yield
        except ValueError as exc:
            if str(exc)=='worker_already_running':raise BudgetRefused('concurrency') from None
            raise

    @contextmanager
    def request(self,report_id,*,concurrent=False):
        from app.collection.worker import exclusive_worker
        if not isinstance(report_id,str) or not re.fullmatch(r'[a-f0-9]{32}',report_id):raise BudgetRefused('duplicate')
        try:
            with (nullcontext() if concurrent else exclusive_worker(self.path.with_suffix('.request.lock'))):
                with self.connect() as db:
                    db.execute('BEGIN IMMEDIATE')
                    if db.execute('SELECT 1 FROM model_calls WHERE report_id=?',(report_id,)).fetchone():raise BudgetRefused('duplicate')
                    day=self.day()
                    if self.limit is not None and db.execute('SELECT count(*) FROM model_calls WHERE budget_day=?',(day,)).fetchone()[0]>=self.limit:raise BudgetRefused('budget')
                    db.execute("INSERT INTO model_calls VALUES(?,?,'reserved')",(report_id,day))
                returned=False
                try:
                    yield
                    returned=True
                finally:
                    with self.connect() as db:db.execute('UPDATE model_calls SET status=? WHERE report_id=?',('returned' if returned else 'failed',report_id))
        except ValueError as exc:
            if str(exc)=='worker_already_running':raise BudgetRefused('concurrency') from None
            raise
