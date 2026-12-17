import hashlib
import ipaddress
import json
import re
import uuid
from calendar import monthrange
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit, urlunsplit

from app.accounts.service import AccountError
from app.collection.config import SOURCES, Source


def public_url(value):
    if not isinstance(value,str) or len(value)>2048:raise AccountError('invalid_source_request')
    value=value.strip()
    if not value:return ''
    try:
        p=urlsplit(value)
        host=(p.hostname or '').encode('idna').decode('ascii').lower()
        if p.scheme!='https' or p.username or p.password or p.port not in (None,443):raise ValueError()
        if host.endswith(('.local','.localhost','.internal')) or not re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}',host):raise ValueError()
        try:ipaddress.ip_address(host)
        except ValueError:pass
        else:raise ValueError()
        if re.search(r'[\x00-\x20\x7f]',value):raise ValueError()
        return urlunsplit(('https',host,p.path or '/',p.query,''))
    except (ValueError,UnicodeError):raise AccountError('invalid_source_request') from None


class SubscriptionService:
    def __init__(self,accounts):
        self.accounts=accounts
        self.verifier=None
        self.collection_status=lambda source_id:'queued'
        self.collection_details=lambda source_id:None
        self._base_catalog={s.id:{'id':s.id,'name':s.name,'url':s.list_url,'kind':'wechat' if s.wechat_only else 'mixed' if s.allow_wechat else 'website',
                            'status':'limited' if s.wechat_only else 'available',
                            'note':'公开入口可能受限，无法保证覆盖公众号全部推送。' if s.wechat_only else '采集官网公开文章，初次补查近7天；图片、附件及校内登录内容会标明缺口，不代表公众号完整同步。' if s.web_profile else '学院官网与可读取的公众号文章补充，文章会标明实际来源。'} for s in SOURCES}
        with accounts.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS follows(user_id TEXT NOT NULL REFERENCES users(id),source_id TEXT NOT NULL,PRIMARY KEY(user_id,source_id));
                CREATE TABLE IF NOT EXISTS follow_collection_starts(user_id TEXT NOT NULL REFERENCES users(id),source_id TEXT NOT NULL,start_at TEXT NOT NULL,PRIMARY KEY(user_id,source_id));
                CREATE TABLE IF NOT EXISTS follow_backfill_requests(user_id TEXT NOT NULL REFERENCES users(id),source_id TEXT NOT NULL,followed_at TEXT NOT NULL,PRIMARY KEY(user_id,source_id));
                CREATE TABLE IF NOT EXISTS follow_versions(user_id TEXT PRIMARY KEY REFERENCES users(id),version TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS removed_sources(user_id TEXT NOT NULL REFERENCES users(id),source_id TEXT NOT NULL,PRIMARY KEY(user_id,source_id));
                CREATE TABLE IF NOT EXISTS source_requests(id TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id),dedupe_key TEXT NOT NULL,name TEXT NOT NULL,url TEXT NOT NULL,note TEXT NOT NULL,status TEXT NOT NULL,source_id TEXT,message TEXT NOT NULL,created_at TEXT NOT NULL,UNIQUE(user_id,dedupe_key));
                CREATE TABLE IF NOT EXISTS source_verification_candidates(request_id TEXT PRIMARY KEY REFERENCES source_requests(id) ON DELETE CASCADE,name TEXT NOT NULL,url TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS registered_sources(id TEXT PRIMARY KEY,name TEXT NOT NULL,url TEXT NOT NULL,seed_urls TEXT NOT NULL,approved_by TEXT NOT NULL REFERENCES users(id),approved_at TEXT NOT NULL);
            ''')
            # Existing follows begin at rollout day, not an invented historical date.
            # INSERT OR IGNORE makes subsequent service creation/login idempotent.
            db.execute('INSERT OR IGNORE INTO follow_collection_starts(user_id,source_id,start_at) SELECT user_id,source_id,? FROM follows',
                       (self._day_start(),))

    def _day_start(self):
        return datetime.fromtimestamp(self.accounts.clock(), ZoneInfo('Asia/Shanghai')).replace(
            hour=0, minute=0, second=0, microsecond=0).isoformat()

    def collection_start(self,source_id):
        """Earliest persisted collection boundary among active followers, or None."""
        with self.accounts.connect() as db:
            return db.execute('SELECT MIN(s.start_at) FROM follow_collection_starts s JOIN follows f ON f.user_id=s.user_id AND f.source_id=s.source_id WHERE f.source_id=?',
                              (source_id,)).fetchone()[0]

    def collection_followed_at(self,source_id):
        """Earliest actual follow day; legacy follows retain their existing day."""
        with self.accounts.connect() as db:
            return db.execute('SELECT MIN(COALESCE(b.followed_at,s.start_at)) FROM follow_collection_starts s JOIN follows f ON f.user_id=s.user_id AND f.source_id=s.source_id LEFT JOIN follow_backfill_requests b ON b.user_id=s.user_id AND b.source_id=s.source_id WHERE f.source_id=?',
                              (source_id,)).fetchone()[0]

    def allows_document(self,owner,document):
        """Require an active owner/source intersection and publication in its window.

        Reference documents retain their existing visibility. Collected documents
        with missing or invalid publication dates cannot establish window membership.
        """
        source_ids=document.get('source_ids')
        if not isinstance(source_ids,list) or not source_ids or any(not isinstance(s,str) for s in source_ids):return False
        with self.accounts.connect() as db:
            starts=[row['start_at'] for row in db.execute(
                'SELECT s.source_id,s.start_at FROM follow_collection_starts s JOIN follows f ON f.user_id=s.user_id AND f.source_id=s.source_id WHERE f.user_id=?',
                (owner,)) if row['source_id'] in source_ids]
        if not starts:return False
        if not str(document.get('key','')).startswith('collected:'):return True
        published=document.get('published_date')
        if not isinstance(published,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',published):return False
        try:published=date.fromisoformat(published)
        except ValueError:return False
        return any(published >= datetime.fromisoformat(start).date() for start in starts)

    def registered_sources(self):
        with self.accounts.connect() as db:rows=db.execute('SELECT * FROM registered_sources ORDER BY approved_at,id').fetchall()
        return tuple(Source(r['id'],r['name'],r['url'],allow_wechat=True,list_class=None,expected_account=r['name'],wechat_only=True,seed_urls=tuple(json.loads(r['seed_urls']))) for r in rows)

    def collector_sources(self):return (*SOURCES,*self.registered_sources())

    @property
    def catalog(self):
        return {**self._base_catalog,**{s.id:{'id':s.id,'name':s.name,'url':s.list_url,'kind':'wechat','status':'available',
            'note':'已接入提供的文章及可发现的公开文章链接；不保证覆盖历史或全部新推送。'} for s in self.registered_sources()}}

    def sources(self,owner=None):
        removed=set()
        if owner is not None:
            with self.accounts.connect() as db:
                removed={row[0] for row in db.execute('SELECT source_id FROM removed_sources WHERE user_id=?',(owner,))}
        return {'sources':[source for source in self.catalog.values() if source['id'] not in removed],'scope':'shared_public'}

    def remove_source(self,owner,source_id):
        if not isinstance(source_id,str) or not re.fullmatch(r'[A-Za-z0-9._-]{1,100}',source_id):raise AccountError('invalid_source',422)
        if source_id not in self.catalog:raise AccountError('not_found',404)
        with self.accounts.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('INSERT OR IGNORE INTO removed_sources VALUES(?,?)',(owner,source_id))
            ids=sorted(row[0] for row in db.execute('SELECT source_id FROM follows WHERE user_id=? AND source_id<>?',(owner,source_id)))
            self._replace(db,owner,ids)
        return self.sources(owner)

    def follows(self,owner):
        with self.accounts.connect() as db:
            ids=[r[0] for r in db.execute('SELECT source_id FROM follows WHERE user_id=? ORDER BY source_id',(owner,))]
            version=db.execute('SELECT version FROM follow_versions WHERE user_id=?',(owner,)).fetchone()
        return {'source_ids':ids,'version':version[0] if version else 'initial'}

    def _replace(self,db,owner,ids):
        # Retain the first start across unfollow/refollow, so existing collected
        # history remains available when the owner follows the same source again.
        # Inactive rows never participate in shared collection or owner visibility.
        db.executemany('DELETE FROM removed_sources WHERE user_id=? AND source_id=?',[(owner,source_id) for source_id in ids])
        day_start=self._day_start()
        followed_day=datetime.fromisoformat(day_start)
        year,month=(followed_day.year,followed_day.month-1) if followed_day.month>1 else (followed_day.year-1,12)
        month_start=followed_day.replace(year=year,month=month,day=min(followed_day.day,monthrange(year,month)[1])).isoformat()
        wechat_ids={s.id for s in SOURCES if s.wechat_only}
        # Registration and following are one transaction: a second connection
        # cannot yet see the newly registered source.
        wechat_ids.update(row[0] for row in db.execute('SELECT id FROM registered_sources'))
        for source_id in ids:
            if source_id in wechat_ids and not db.execute('SELECT 1 FROM follow_collection_starts WHERE user_id=? AND source_id=?',(owner,source_id)).fetchone():
                db.execute('INSERT INTO follow_backfill_requests VALUES(?,?,?)',(owner,source_id,day_start))
        db.executemany('INSERT OR IGNORE INTO follow_collection_starts VALUES(?,?,?)',
                       [(owner,source_id,month_start if source_id in wechat_ids else day_start) for source_id in ids])
        old=[r[0] for r in db.execute('SELECT source_id FROM follows WHERE user_id=? ORDER BY source_id',(owner,))]
        if old!=ids:
            db.execute('DELETE FROM follows WHERE user_id=?',(owner,))
            db.executemany('INSERT INTO follows VALUES(?,?)',[(owner,s) for s in ids])
            db.execute('INSERT OR REPLACE INTO follow_versions VALUES(?,?)',(owner,uuid.uuid4().hex))

    def replace_follows(self,owner,ids):
        if not isinstance(ids,list) or len(ids)>100 or any(not isinstance(i,str) or i not in self.catalog for i in ids):raise AccountError('invalid_sources')
        ids=sorted(set(ids))
        with self.accounts.connect() as db:
            db.execute('BEGIN IMMEDIATE');self._replace(db,owner,ids)
        return self.follows(owner)

    def _present(self,row,admin=False):
        r=dict(row)
        result={k:r[k] for k in ('id','name','url','note','status','source_id','message','created_at')}
        result['name']=r['name'] or '链接来源（待识别名称）'
        result['candidate']=self.catalog.get(r['source_id']) if r['source_id'] else None
        result['collection_state']='shared' if r['status']=='connected' and r['source_id'] in self.catalog else 'not_started'
        if r['source_id'] and r['source_id'] in self.catalog and self.catalog[r['source_id']]['kind']=='wechat':
            result['collection_state']=self.collection_status(r['source_id'])
            monitoring=self.collection_details(r['source_id'])
            if monitoring is not None:result['monitoring']=monitoring
        if admin:result['username']=r['username']
        return result

    def requests(self,owner=None):
        with self.accounts.connect() as db:
            if owner is None:
                rows=db.execute('SELECT r.*,u.username FROM source_requests r JOIN users u ON u.id=r.user_id ORDER BY r.created_at DESC,r.id LIMIT 1000').fetchall()
            else:rows=db.execute('SELECT * FROM source_requests WHERE user_id=? ORDER BY created_at DESC,id',(owner,)).fetchall()
        checks=self.verifier.results([r['id'] for r in rows]) if self.verifier else {}
        with self.accounts.connect() as db:ready={r[0] for r in db.execute('SELECT request_id FROM source_verification_candidates')}
        items=[]
        for row in rows:
            available=row['status']=='pending' and row['id'] in ready and checks.get(row['id'],{}).get('state')=='needs_review'
            item={**self._present(row,owner is None),'registration_ready':available}
            if row['id'] in checks:item['verification']=checks[row['id']]
            if available:
                message='已读到公开文章并识别公众号，请核对来源后接入并关注。'
                item['message']=message
                item['verification']={**item['verification'],'message':message}
            items.append(item)
        return {'requests':items}

    def _register_candidate(self,db,row,actor):
        candidate=db.execute("SELECT c.name,c.url FROM source_verification_candidates c JOIN source_verifications v ON v.request_id=c.request_id WHERE c.request_id=? AND v.state='needs_review'",(row['id'],)).fetchone()
        if row['status']!='pending' or not candidate or candidate['name']!=row['name'] or candidate['url']!=row['url']:
            raise AccountError('candidate_not_ready',409)
        source_id=next((sid for sid,s in self._base_catalog.items() if s['name']==candidate['name']),None)
        if source_id is None:
            source_id='wx-'+hashlib.sha256(candidate['name'].casefold().encode()).hexdigest()[:24]
            old=db.execute('SELECT seed_urls FROM registered_sources WHERE id=?',(source_id,)).fetchone()
            seeds=list(dict.fromkeys([*(json.loads(old['seed_urls']) if old else []),candidate['url']]))
            if len(seeds)>20:raise AccountError('source_capacity',429)
            if not old and db.execute('SELECT count(*) FROM registered_sources').fetchone()[0]>=1000:raise AccountError('source_capacity',429)
            db.execute('INSERT INTO registered_sources VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET seed_urls=excluded.seed_urls',
                       (source_id,candidate['name'],candidate['url'],json.dumps(seeds),actor,datetime.now(timezone.utc).isoformat()))
        return source_id

    def connect(self,owner,request_id):
        if not isinstance(request_id,str) or not re.fullmatch(r'[a-f0-9]{32}',request_id):raise AccountError('not_found',404)
        with self.accounts.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT * FROM source_requests WHERE id=? AND user_id=?',(request_id,owner)).fetchone()
            if not row:raise AccountError('not_found',404)
            ids=[r[0] for r in db.execute('SELECT source_id FROM follows WHERE user_id=?',(owner,))]
            source_id=row['source_id'] if row['status'] in ('awaiting_confirmation','connected') and row['source_id'] in self.catalog else self._register_candidate(db,row,owner)
            if len(ids)>=100 and source_id not in ids:raise AccountError('follow_capacity',429)
            self._replace(db,owner,sorted(set(ids+[source_id])))
            if row['status']!='connected':
                message='已接入并关注，后台将定期检查可发现的公开文章。'
                db.execute("UPDATE source_requests SET status='connected',source_id=?,message=? WHERE id=?",(source_id,message,request_id))
                if self.verifier:self.verifier.record_review(db,request_id,'awaiting_confirmation',source_id,message)
        return self.requests(owner)

    def approve(self,request_id,reviewer):
        if not isinstance(request_id,str) or not re.fullmatch(r'[a-f0-9]{32}',request_id):raise AccountError('not_found',404)
        with self.accounts.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            admin=db.execute("SELECT id FROM users WHERE id=? AND role='admin'",(reviewer,)).fetchone()
            if not admin:raise AccountError('admin_required',403)
            row=db.execute('SELECT * FROM source_requests WHERE id=?',(request_id,)).fetchone()
            if not row:raise AccountError('not_found',404)
            if row['status'] in ('awaiting_confirmation','connected'):return self.requests()
            source_id=self._register_candidate(db,row,reviewer)
            message='管理员已同意接入，请核对来源后确认并关注。'
            db.execute("UPDATE source_requests SET status='awaiting_confirmation',source_id=?,message=? WHERE id=?",(source_id,message,request_id))
            if self.verifier:self.verifier.record_review(db,request_id,'awaiting_confirmation',source_id,message)
        return self.requests()

    def submit(self,owner,name,url,note):
        if not isinstance(name,str) or len(name)>120 or not isinstance(note,str) or len(note)>500:raise AccountError('invalid_source_request')
        name=name.strip();url=public_url(url);note=note.strip()
        if not name and not url:raise AccountError('invalid_source_request')
        if re.search(r'[\x00-\x1f\x7f]',name) or '\x00' in note:raise AccountError('invalid_source_request')
        key=hashlib.sha256(json.dumps([name.casefold(),url],ensure_ascii=False).encode()).hexdigest()
        with self.accounts.connect() as db:
            previous=db.execute('SELECT id FROM source_requests WHERE user_id=? AND dedupe_key=?',(owner,key)).fetchone()
            if not previous and not name and url:
                previous=db.execute("SELECT id FROM source_requests r WHERE user_id=? AND url=? AND (status IN ('awaiting_confirmation','connected') OR EXISTS(SELECT 1 FROM source_verification_candidates c WHERE c.request_id=r.id)) ORDER BY created_at DESC LIMIT 1",(owner,url)).fetchone()
            if previous:
                if self.verifier:self.verifier.enqueue(owner,previous['id'])
                return self.requests(owner)
        if not self.accounts.consume_attempt('source-request:'+owner,limit=10,window=3600):raise AccountError('rate_limited',429)
        with self.accounts.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT count(*) FROM source_requests WHERE user_id=?',(owner,)).fetchone()[0]>=20 or db.execute('SELECT count(*) FROM source_requests').fetchone()[0]>=1000:raise AccountError('request_capacity',429)
            request_id=uuid.uuid4().hex
            db.execute('INSERT OR IGNORE INTO source_requests VALUES(?,?,?,?,?,?,?,?,?,?)',
                       (request_id,owner,key,name,url,note,'pending',None,'申请已提交，即将独立核验来源与读取能力。',datetime.now(timezone.utc).isoformat()))
            request_id=db.execute('SELECT id FROM source_requests WHERE user_id=? AND dedupe_key=?',(owner,key)).fetchone()[0]
        if self.verifier:self.verifier.enqueue(owner,request_id)
        return self.requests(owner)

    def review(self,request_id,status,source_id,message):
        if not isinstance(request_id,str) or not re.fullmatch(r'[a-f0-9]{32}',request_id):raise AccountError('not_found',404)
        if status not in ('awaiting_confirmation','limited','unavailable') or not isinstance(message,str) or not message.strip() or len(message)>500 or '\x00' in message:raise AccountError('invalid_review')
        if status=='awaiting_confirmation' and (not isinstance(source_id,str) or source_id not in self.catalog):raise AccountError('unverified_source')
        if status!='awaiting_confirmation' and source_id is not None:raise AccountError('invalid_review')
        with self.accounts.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT status FROM source_requests WHERE id=?',(request_id,)).fetchone()
            if not row:raise AccountError('not_found',404)
            if row['status']=='connected':raise AccountError('already_connected',409)
            db.execute('UPDATE source_requests SET status=?,source_id=?,message=? WHERE id=?',(status,source_id,message.strip(),request_id))
            if self.verifier:self.verifier.record_review(db,request_id,status,source_id,message.strip())
        return self.requests()

    def confirm(self,owner,request_id,source_id):
        if not isinstance(request_id,str):raise AccountError('not_found',404)
        with self.accounts.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT * FROM source_requests WHERE id=? AND user_id=?',(request_id,owner)).fetchone()
            if not row:raise AccountError('not_found',404)
            if row['source_id']!=source_id:raise AccountError('candidate_changed',409)
            if row['status']=='connected':pass
            elif row['status']!='awaiting_confirmation' or row['source_id'] not in self.catalog:raise AccountError('not_ready',409)
            else:
                ids=sorted(set([r[0] for r in db.execute('SELECT source_id FROM follows WHERE user_id=?',(owner,))]+[row['source_id']]))
                self._replace(db,owner,ids)
                db.execute("UPDATE source_requests SET status='connected',message='已确认来源并加入你的关注。' WHERE id=? AND user_id=?",(request_id,owner))
        return self.requests(owner)
