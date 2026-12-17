"""Owner-local, persistent scoring; network work never runs in profile requests."""
import hashlib
import json
import threading
import uuid
from urllib.parse import urlsplit

from .matching import FIELDS
from .scoring import pending_rating, weighted_rating,SYSTEM_PROMPT
from .initial_rating import basic_rating
from .rules import RULES


def context(profile):
    evaluation=profile.get('evaluation',{})
    return {**{key:profile[key] for key in FIELDS},
            'evaluation':{key:value for key,value in evaluation.items() if key not in ('priority','weights','ai_consent') and value!=''}}


def cache_key(profile,document):
    parsed=urlsplit(document['url'])
    host=(parsed.hostname or '').lower()
    port=parsed.port
    if port and (parsed.scheme,port) not in {('http',80),('https',443)}:host+=':'+str(port)
    article={'url':host+parsed.path.rstrip('/')+('?' + parsed.query if parsed.query else ''),
             'title':document['title'],'text':document['text'],
             'content_complete':document.get('content_complete',False)}
    return hashlib.sha256(json.dumps(['direction-score-v1',context(profile),article],sort_keys=True,ensure_ascii=False).encode()).hexdigest()


class AssessmentQueue:
    def __init__(self,service,scorer):
        self.service,self.scorer=service,scorer
        self.lock=threading.Lock()
        self.recovered=False

    def recover(self,db):
        if not self.recovered:
            rating=pending_rating('failed','上次评分进程中断；未自动重试。修改评分资料后可重新评估。')
            db.execute("UPDATE direction_ratings SET state='ready',data=? WHERE state='running'",(json.dumps(rating,ensure_ascii=False),))
            self.recovered=True

    def key(self,profile,document):
        policies=getattr(self.scorer,'policies',None)
        revision=policies.revision() if policies and hasattr(policies,'revision') else 'none'
        model=getattr(getattr(self.scorer,'generator',None),'_model','unknown')
        prompt=hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest()
        awards=getattr(self.scorer,'awards',None)
        award_revision=awards.revision() if awards and hasattr(awards,'revision') else 'none'
        return hashlib.sha256(json.dumps(['assessment-cache-v3',cache_key(profile,document),revision,award_revision,RULES,model,prompt],ensure_ascii=False,sort_keys=True).encode()).hexdigest()

    @staticmethod
    def prioritize(profile,documents):
        return sorted(documents,key=lambda d:(-basic_rating(profile,d)['range']['min'],d['key']))

    def placeholder(self,profile=None):
        if profile is not None and profile.get('evaluation',{}).get('ai_consent') is not True:
            return pending_rating('unavailable','尚未同意将方向资料发送到 DeepSeek API；本地关联结果仍保留。')
        if not self.scorer.configured:return pending_rating('unavailable','服务端暂未启用可用的AI评分，关联结果仍保留。')
        problem=getattr(self.scorer,'problem',None)
        if problem:return pending_rating('unavailable',problem)
        budget=getattr(self.scorer,'budget',None)
        if budget and not budget.available():return pending_rating('budget','今日AI请求额度已用完，后台将在额度恢复后继续。')
        return pending_rating()

    def attach(self,db,profile,document,placeholder):
        row=db.execute('SELECT data FROM direction_ratings WHERE cache_key=?',(self.key(profile,document),)).fetchone()
        if not row and document.get('initial_follow_backfill') is True:
            placeholder=pending_rating('unavailable','历史补采仅进行本机关联与参考评分，不自动发送到模型。')
        return weighted_rating(json.loads(row[0]) if row else placeholder,profile)

    def run_once(self):
        if not self.scorer.configured or getattr(self.scorer,'problem',None) or not self.lock.acquire(blocking=False):return 0
        try:return self._run()
        finally:self.lock.release()

    def _run(self):
        service=self.service
        with service.scan_lock:
            snapshot=service.get()
            if snapshot['profile'] is None:return 0
            profile=snapshot['profile'];version=snapshot['version']
            if profile.get('evaluation',{}).get('ai_consent') is not True:return 0
            documents=service.documents()
            matches={m['key']:m for m in snapshot['matches']}
            candidates=[];seen=set()
            with service.connect() as db:
                self.recover(db)
                for document in self.prioritize(profile,documents):
                    # Finding old articles must not trigger a new batch of paid
                    # requests, even when the owner previously enabled AI scores.
                    if document.get('initial_follow_backfill') is True:continue
                    match=matches.get(document['key'])
                    owned=document['key'].startswith('imported:')
                    if not match or match['status']=='excluded' or (match['status']!='related' and not owned):continue
                    if owned and (document.get('status') in {'queued','running'} or not document['text'].strip()):continue
                    key=self.key(profile,document)
                    if key in seen:continue
                    seen.add(key)
                    if db.execute('SELECT 1 FROM direction_ratings WHERE cache_key=?',(key,)).fetchone():continue
                    candidates.append((key,document))
                    if len(candidates)==4:break
                if not candidates:return 0
                placeholder=self.placeholder(profile)
                if placeholder['status']=='budget':return 0
                # Commit the attempt before sending. A crash is terminal, not a
                # reason for another paid request during the next scan.
                db.commit()
                db.execute('BEGIN IMMEDIATE')
                current=db.execute('SELECT version FROM profile WHERE id=1').fetchone()
                if current is None or current[0]!=version:return 0
                request_id=uuid.uuid4().hex
                for key,_ in candidates:
                    db.execute("INSERT INTO direction_ratings(cache_key,data,state,attempt_id) VALUES(?,?,'running',?)",(key,json.dumps(placeholder,ensure_ascii=False),request_id))
        try:
            ratings=self.scorer.evaluate_batch(profile,[document for _,document in candidates],request_id)
            if not isinstance(ratings,dict):ratings={}
        except Exception:
            ratings={}
        with service.scan_lock:
            # Only update rows allocated above. Profile deletion/real profile
            # edits remove them, so a late response cannot recreate private data.
            with service.connect() as db:
                for key,document in candidates:
                    rating=ratings.get(document['key'])
                    if not isinstance(rating,dict):rating=pending_rating('failed','AI评分未形成有效结果，原有文章与关联依据仍保留。')
                    if rating['status']=='budget':
                        db.execute("DELETE FROM direction_ratings WHERE cache_key=? AND state='running' AND attempt_id=?",(key,request_id))
                    else:
                        db.execute("UPDATE direction_ratings SET data=?,state='ready' WHERE cache_key=? AND state='running' AND attempt_id=?",(json.dumps(rating,ensure_ascii=False),key,request_id))
            # Re-read latest profile, sources and fingerprints; never write the
            # old model snapshot directly into the current match projection.
            service._scan()
        return len(candidates)
