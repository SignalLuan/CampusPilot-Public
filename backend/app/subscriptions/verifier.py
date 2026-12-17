"""Durable immediate verification jobs, independent of collection and model queues."""
import json
import re
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timezone

from app.accounts.service import AccountError
from .service import public_url

STATES={'queued','checking','verified','needs_link','needs_review','limited','failed'}


def display_text(value,limit):
    return ' '.join(''.join(char if ord(char)>=32 and ord(char)!=127 else ' ' for char in value).split())[:limit]


class SourceVerificationService:
    def __init__(self,subscriptions,probe,*,clock=time.time):
        self.subscriptions=subscriptions;self.accounts=subscriptions.accounts
        self.probe=probe;self.clock=clock;self.wake=threading.Event();self.stopped=threading.Event();self.thread=None
        with self.accounts.connect() as db:
            db.executescript('''CREATE TABLE IF NOT EXISTS source_verifications(
                request_id TEXT PRIMARY KEY REFERENCES source_requests(id) ON DELETE CASCADE,
                state TEXT NOT NULL,message TEXT NOT NULL,evidence TEXT NOT NULL,attempts INTEGER NOT NULL,
                checked_at TEXT,run_token TEXT,lease_until REAL NOT NULL,scheduled_at REAL NOT NULL);''')
            # Existing pending requests are not stranded after this feature is installed.
            db.execute("INSERT OR IGNORE INTO source_verifications SELECT id,'queued','已排队，独立核验即将开始。','[]',0,NULL,NULL,0,? FROM source_requests WHERE status='pending'",(self.clock(),))
        subscriptions.verifier=self

    def results(self,ids):
        if not ids:return {}
        with self.accounts.connect() as db:
            rows=db.execute('SELECT * FROM source_verifications WHERE request_id IN ('+','.join('?' for _ in ids)+')',ids).fetchall()
        return {row['request_id']:{'state':row['state'],'message':row['message'],'evidence':json.loads(row['evidence']),
                                  'attempts':row['attempts'],'checked_at':row['checked_at']} for row in rows}

    def enqueue(self,owner,request_id,*,force=False):
        with self.accounts.connect() as db:
            row=db.execute('SELECT id FROM source_requests WHERE id=? AND user_id=?',(request_id,owner)).fetchone()
            if not row:raise AccountError('not_found',404)
            current=db.execute('SELECT state FROM source_verifications WHERE request_id=?',(request_id,)).fetchone()
            if current and (not force or current['state'] in ('queued','checking')):
                self.wake.set();return
        if force and not self.accounts.consume_attempt('source-verification:'+owner,limit=10,window=3600):raise AccountError('rate_limited',429)
        with self.accounts.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('DELETE FROM source_verification_candidates WHERE request_id=?',(request_id,))
            if force:
                db.execute("UPDATE source_verifications SET state='queued',message='已重新排队，独立核验即将开始。',evidence='[]',checked_at=NULL,run_token=NULL,lease_until=0,scheduled_at=? WHERE request_id=? AND state NOT IN ('queued','checking')",(self.clock(),request_id))
            db.execute("INSERT OR IGNORE INTO source_verifications VALUES(?,'queued','已排队，独立核验即将开始。','[]',0,NULL,NULL,0,?)",(request_id,self.clock()))
        self.wake.set()

    def run_once(self):
        with self.accounts.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute("SELECT r.id,r.name,r.url,r.note,r.status,r.source_id FROM source_verifications v JOIN source_requests r ON r.id=v.request_id WHERE v.state='queued' OR(v.state='checking' AND v.lease_until<=?) ORDER BY v.scheduled_at,r.id LIMIT 1",(self.clock(),)).fetchone()
            if not row:return False
            request=dict(row);token=uuid.uuid4().hex
            if request['status']!='pending' and request['source_id'] in self.subscriptions.catalog:
                request['url']=self.subscriptions.catalog[request['source_id']]['url']
            db.execute("UPDATE source_verifications SET state='checking',message='正在核对来源与公开读取能力，采集任务尚未启动。',run_token=?,lease_until=?,attempts=attempts+1 WHERE request_id=?",(token,self.clock()+120,row['id']))
        try:
            result=self.probe(request)
            hint=result.get('source_hint')
            state=result.get('state')
            if state not in STATES-{'queued','checking'}:raise ValueError('invalid_verification_result')
            message=result.get('message')
            if not isinstance(message,str) or not message.strip():raise ValueError('invalid_verification_message')
            message=display_text(message,1500)
            evidence=[]
            for item in result.get('evidence',[])[:5]:
                url=public_url(item['url'])
                if url and isinstance(item.get('title'),str):evidence.append({'url':url,'title':display_text(item['title'],200)})
            source_id=result.get('source_id')
            if state=='verified' and (not isinstance(source_id,str) or source_id not in self.subscriptions.catalog):
                state='needs_review';source_id=None
            identified_name=result.get('identified_name')
            identified_url=result.get('identified_url')
            effective_name=request['name'];effective_url=request['url']
            if not effective_name and isinstance(identified_name,str) and 0<len(identified_name.strip())<=120 and not re.search(r'[\x00-\x1f\x7f]',identified_name):
                trusted_name=self.subscriptions.catalog.get(source_id,{}).get('name') if state=='verified' else hint.get('name') if isinstance(hint,dict) and hint.get('url')==effective_url else None
                if trusted_name==identified_name:effective_name=identified_name.strip()
            if not effective_url and state in ('needs_review','verified') and isinstance(identified_url,str):
                from app.importing.browser import article_url
                discovered=public_url(identified_url)
                trusted_link=isinstance(hint,dict) and hint.get('name')==effective_name and hint.get('url')==discovered
                if state=='verified':trusted_link=self.subscriptions.catalog.get(source_id,{}).get('name')==effective_name
                if trusted_link and article_url(discovered):effective_url=discovered
        except Exception:
            state='failed';message='本次公开来源核验暂时失败，可稍后重试或补充一篇公开文章链接。';evidence=[];source_id=None;hint=None
            effective_name=request['name'];effective_url=request['url']
        with self.accounts.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            active=db.execute("SELECT request_id FROM source_verifications WHERE request_id=? AND state='checking' AND run_token=?",(request['id'],token)).fetchone()
            if active:
                db.execute("UPDATE source_requests SET name=?,url=? WHERE id=? AND status='pending'",(effective_name,effective_url,request['id']))
                db.execute('DELETE FROM source_verification_candidates WHERE request_id=?',(request['id'],))
                if state=='needs_review' and isinstance(hint,dict) and hint.get('name')==effective_name and hint.get('url')==effective_url:
                    from app.importing.browser import article_url
                    if article_url(public_url(hint['url'])):
                        db.execute('INSERT INTO source_verification_candidates VALUES(?,?,?)',(request['id'],hint['name'],hint['url']))
                db.execute('UPDATE source_verifications SET state=?,message=?,evidence=?,checked_at=?,run_token=NULL,lease_until=0 WHERE request_id=?',
                           (state,message,json.dumps(evidence,ensure_ascii=False),datetime.now(timezone.utc).isoformat(),request['id']))
                if state=='verified':
                    db.execute("UPDATE source_requests SET status='awaiting_confirmation',source_id=?,message=? WHERE id=? AND status='pending'",(source_id,message,request['id']))
                else:
                    db.execute("UPDATE source_requests SET message=? WHERE id=? AND status='pending'",(message,request['id']))
        return True

    def record_review(self,db,request_id,status,source_id,message):
        """Same transaction as manual review; revoke any old in-flight completion token."""
        source=self.subscriptions.catalog.get(source_id)
        if source is None and source_id:
            row=db.execute('SELECT name,url FROM registered_sources WHERE id=?',(source_id,)).fetchone()
            if row:source=dict(row)
        db.execute('DELETE FROM source_verification_candidates WHERE request_id=?',(request_id,))
        evidence=[{'url':source['url'],'title':source['name']}] if source else []
        state='verified' if status=='awaiting_confirmation' else 'limited' if status=='limited' else 'failed'
        checked=datetime.now(timezone.utc).isoformat()
        db.execute('''INSERT INTO source_verifications VALUES(?,?,?,?,0,?,NULL,0,?)
                      ON CONFLICT(request_id) DO UPDATE SET state=excluded.state,message=excluded.message,
                      evidence=excluded.evidence,checked_at=excluded.checked_at,run_token=NULL,lease_until=0''',
                   (request_id,state,display_text(message,1500),json.dumps(evidence,ensure_ascii=False),checked,self.clock()))

    def _run(self):
        while not self.stopped.is_set():
            self.wake.clear()
            try:
                if self.run_once():continue
            except (OSError,ValueError,sqlite3.Error):pass
            self.wake.wait(1)

    def start(self):
        if self.thread and self.thread.is_alive():return
        self.stopped.clear()
        self.thread=threading.Thread(target=self._run,name='source-verifier',daemon=True)
        self.thread.start();self.wake.set()

    def stop(self):
        self.stopped.set();self.wake.set()
        if self.thread:self.thread.join(timeout=90)
