"""Persistent private conversations. GET never initiates model work."""
import hashlib
import json
import re
import threading
import uuid
import sqlite3
import math
import urllib.error
import socket
from datetime import datetime, timezone
from contextlib import ExitStack
from concurrent.futures import ThreadPoolExecutor
from functools import wraps
from zoneinfo import ZoneInfo
from app.importing.public import public_text
from app.eligibility.rules import validate_facts,evaluate

from app.model_budget import BudgetRefused
from app.collection.worker import exclusive_worker
from . import images as image_store


class AssistantError(ValueError):
    def __init__(self, code, status=422):
        self.code,self.status=code,status
        super().__init__(code)


def now():return datetime.now(timezone.utc).isoformat()
def ident(value):return isinstance(value,str) and re.fullmatch(r'[a-f0-9]{32}',value)


def guarded(method):
    @wraps(method)
    def call(self,owner,conversation_id,*args,**kwargs):
        with self.gate(conversation_id):return method(self,owner,conversation_id,*args,**kwargs)
    return call


class AssistantService:
    def __init__(self, accounts, resolver, generator, budget, *, profiles=None):
        self.accounts,self.resolve,self.generator,self.budget=accounts,resolver,generator,budget
        self.profiles=profiles or (lambda _:dict(profile=None,version=None))
        self.stopped=threading.Event();self.thread=None;self.owner=None
        self.gates={};self.gates_lock=threading.Lock()
        self.actions=None
        with accounts.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS assistant_conversations(
                    id TEXT PRIMARY KEY,owner_id TEXT NOT NULL REFERENCES users(id),title TEXT NOT NULL,
                    notice_ids TEXT NOT NULL,use_profile INTEGER NOT NULL DEFAULT 0,revision INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS assistant_turns(
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,id TEXT NOT NULL UNIQUE,
                    conversation_id TEXT NOT NULL REFERENCES assistant_conversations(id) ON DELETE CASCADE,
                    request_key TEXT NOT NULL,question TEXT NOT NULL,status TEXT NOT NULL,
                    revision INTEGER NOT NULL,sources TEXT NOT NULL,profile_version TEXT,profile_dependent INTEGER NOT NULL,
                    answer TEXT,reason TEXT,created_at TEXT NOT NULL,UNIQUE(conversation_id,request_key));
                CREATE INDEX IF NOT EXISTS assistant_owner ON assistant_conversations(owner_id,updated_at);
            ''')
            if 'dispatched_at' not in {r[1] for r in db.execute('PRAGMA table_info(assistant_turns)')}:
                db.execute('ALTER TABLE assistant_turns ADD COLUMN dispatched_at TEXT')
            if 'intent' not in {r[1] for r in db.execute('PRAGMA table_info(assistant_turns)')}:
                db.execute("ALTER TABLE assistant_turns ADD COLUMN intent TEXT NOT NULL DEFAULT 'chat'")
            if 'facts' not in {r[1] for r in db.execute('PRAGMA table_info(assistant_conversations)')}:
                db.execute("ALTER TABLE assistant_conversations ADD COLUMN facts TEXT NOT NULL DEFAULT '{}'")
            if 'facts_snapshot' not in {r[1] for r in db.execute('PRAGMA table_info(assistant_turns)')}:
                db.execute("ALTER TABLE assistant_turns ADD COLUMN facts_snapshot TEXT NOT NULL DEFAULT '{}'")
            if 'pinned' not in {r[1] for r in db.execute('PRAGMA table_info(assistant_conversations)')}:
                db.execute('ALTER TABLE assistant_conversations ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0')
            for column,declaration in [('delivery',"TEXT NOT NULL DEFAULT 'queued'"),('execution_started','INTEGER NOT NULL DEFAULT 0')]:
                if column not in {r[1] for r in db.execute('PRAGMA table_info(assistant_turns)')}:
                    db.execute(f'ALTER TABLE assistant_turns ADD COLUMN {column} {declaration}')
            for column,declaration in [('thinking','INTEGER NOT NULL DEFAULT 0'),('image_signature',"TEXT NOT NULL DEFAULT '[]'")]:
                if column not in {r[1] for r in db.execute('PRAGMA table_info(assistant_turns)')}:
                    db.execute(f'ALTER TABLE assistant_turns ADD COLUMN {column} {declaration}')
            image_store.install(db)

    def gate(self,conversation_id):
        with self.gates_lock:return self.gates.setdefault(conversation_id,threading.RLock())

    def _owned(self,db,owner,conversation_id):
        if not ident(conversation_id):raise AssistantError('conversation_not_found',404)
        row=db.execute('SELECT * FROM assistant_conversations WHERE id=? AND owner_id=?',(conversation_id,owner)).fetchone()
        if row is None:raise AssistantError('conversation_not_found',404)
        return row

    def _resolve(self,key,owner):
        if isinstance(key,str) and key.startswith('imported:'):
            return self.resolve.for_owner(key,owner)
        return self.resolve(key)

    def _documents(self, keys, *, allow_empty=True, owner=None):
        if (not isinstance(keys,list) or len(keys)>5 or any(not isinstance(k,str) or len(k)>120 for k in keys)
            or len(keys)!=len(set(keys)) or not allow_empty and not keys):
            raise AssistantError('select_one_to_five_notices')
        documents=[];seen_urls=set()
        for key in keys:
            try:document=self._resolve(key,owner)
            except (ValueError,OSError,KeyError):raise AssistantError('notice_unavailable',409) from None
            text=document.get('text')
            if not isinstance(text,str) or not text.strip():raise AssistantError('notice_text_unavailable',409)
            if len(text)>6000:raise AssistantError('notice_too_long_choose_shorter')
            identity=document.get('url',key)
            if identity in seen_urls:continue
            seen_urls.add(identity)
            documents.append({**document,'fingerprint':hashlib.sha256(text.encode('utf-8')).hexdigest()})
        if sum(len(d['text']) for d in documents)>20000:raise AssistantError('materials_too_long_select_fewer')
        return documents

    @staticmethod
    def _summary(row):
        return dict(id=row['id'],title=row['title'],notice_ids=json.loads(row['notice_ids']),
                    use_profile=bool(row['use_profile']),pinned=bool(row['pinned']),facts=json.loads(row['facts']),revision=row['revision'],updated_at=row['updated_at'])

    def _turn(self,row,db=None):
        if db is None:
            with self.accounts.connect() as connection:return self._turn(row,connection)
        return dict(id=row['id'],text=row['question'],status=row['status'],reason=row['reason'],
            answer=json.loads(row['answer']) if row['answer'] else None,profile_dependent=bool(row['profile_dependent']),
            sources=json.loads(row['sources']),created_at=row['created_at'],seq=row['seq'],intent=row['intent'],
            thinking=bool(row['thinking']),images=image_store.metadata(db,row))

    def image(self,owner,conversation_id,image_id):
        with self.accounts.connect() as db:
            self._owned(db,owner,conversation_id)
            row=db.execute('SELECT i.data,i.content_type FROM assistant_images i JOIN assistant_turns t ON t.id=i.turn_id WHERE i.id=? AND t.conversation_id=?',(image_id,conversation_id)).fetchone()
            if row is None:raise AssistantError('image_not_found',404)
            return dict(data=row['data'],content_type=row['content_type'])

    def list(self,owner):
        with self.accounts.connect() as db:
            return [self._summary(r) for r in db.execute('SELECT * FROM assistant_conversations WHERE owner_id=? ORDER BY pinned DESC,updated_at DESC,id',(owner,))]

    def create(self,owner,notice_ids):
        notice_ids=[d['key'] for d in self._documents(notice_ids,owner=owner)]
        key=uuid.uuid4().hex;stamp=now()
        with self.accounts.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT count(*) FROM assistant_conversations WHERE owner_id=?',(owner,)).fetchone()[0]>=100:
                raise AssistantError('conversation_capacity',409)
            db.execute('INSERT INTO assistant_conversations(id,owner_id,title,notice_ids,use_profile,revision,created_at,updated_at) VALUES(?,?,?,?,0,1,?,?)',
                       (key,owner,'新对话',json.dumps(notice_ids),stamp,stamp))
        return self.get(owner,key)

    def get(self,owner,conversation_id,*,before=None):
        if before is not None and (type(before) is not int or not 0<before<2**63):raise AssistantError('invalid_cursor')
        with self.accounts.connect() as db:
            row=self._owned(db,owner,conversation_id)
            result=self._summary(row)
            rows=db.execute('SELECT * FROM assistant_turns WHERE conversation_id=? AND seq<? ORDER BY seq DESC LIMIT 21',(conversation_id,before or 2**63-1)).fetchall()
            page=rows[:20]
            result['turns']=[self._turn(r,db) for r in reversed(page)]
            result.update(has_more=len(rows)>20,next_before=page[-1]['seq'] if len(rows)>20 else None)
        waiting=any(t['status']=='queued' for t in result['turns'])
        result['wait_reason']='model_unavailable' if waiting and not self.generator.configured else 'budget' if waiting and not self.budget.available() else 'queue' if waiting else None
        return result

    @guarded
    def update(self,owner,conversation_id,changes):
        if not isinstance(changes,dict) or not changes or set(changes)-{'title','notice_ids','use_profile','facts','pinned'}:
            raise AssistantError('invalid_changes')
        if 'notice_ids' in changes:changes={**changes,'notice_ids':[d['key'] for d in self._documents(changes['notice_ids'],owner=owner)]}
        if 'title' in changes and (not isinstance(changes['title'],str) or not changes['title'].strip() or len(changes['title'])>80):
            raise AssistantError('invalid_title')
        if 'use_profile' in changes and type(changes['use_profile']) is not bool:raise AssistantError('invalid_profile_choice')
        if 'pinned' in changes and type(changes['pinned']) is not bool:raise AssistantError('invalid_changes')
        if 'facts' in changes:
            try:changes={**changes,'facts':validate_facts(changes['facts'])}
            except ValueError:raise AssistantError('invalid_facts') from None
        with self.accounts.connect() as db:
            db.execute('BEGIN IMMEDIATE');row=self._owned(db,owner,conversation_id)
            sensitive=any(k in changes and (json.dumps(changes[k])!=row[k] if k in ('notice_ids','facts') else changes[k]!=bool(row[k])) for k in ('notice_ids','use_profile','facts'))
            db.execute('UPDATE assistant_conversations SET title=?,notice_ids=?,use_profile=?,revision=?,updated_at=?,facts=? WHERE id=?',
                (changes.get('title',row['title']),json.dumps(changes['notice_ids']) if 'notice_ids' in changes else row['notice_ids'],
                 int(changes.get('use_profile',row['use_profile'])),row['revision']+int(sensitive),now(),json.dumps(changes['facts']) if 'facts' in changes else row['facts'],conversation_id))
            if 'pinned' in changes:db.execute('UPDATE assistant_conversations SET pinned=? WHERE id=?',(int(changes['pinned']),conversation_id))
            if sensitive:
                db.execute("UPDATE assistant_turns SET status='interrupted',reason='settings_changed' WHERE conversation_id=? AND status IN ('queued','running')",(conversation_id,))
        return self.get(owner,conversation_id)

    @guarded
    def delete(self,owner,conversation_id):
        with self.accounts.connect() as db:
            self._owned(db,owner,conversation_id)
            db.execute('DELETE FROM assistant_conversations WHERE id=?',(conversation_id,))

    @guarded
    def cancel(self,owner,conversation_id):
        with self.accounts.connect() as db:
            self._owned(db,owner,conversation_id)
            db.execute("UPDATE assistant_turns SET status='interrupted',reason='cancelled_may_have_been_sent' WHERE conversation_id=? AND status IN ('queued','running')",(conversation_id,))
        return self.get(owner,conversation_id)

    def send(self,owner,conversation_id,request_key,text,*,expected_revision=None,intent='chat',direct=False,images=None,thinking=False):
        if type(thinking) is not bool:raise AssistantError('invalid_thinking_choice')
        try:normalized,signature=image_store.normalize(images)
        except image_store.ImageError as error:raise AssistantError(error.code,error.status) from None
        if intent=='chat' and self.actions is not None and not normalized:
            from .intent import requests_plan
            if requests_plan(text):intent='plan'
        if normalized and intent=='plan':raise AssistantError('plan_images_analyze_in_chat_first')
        if normalized and isinstance(text,str) and not text.strip():text=image_store.DEFAULT_QUESTION
        if intent not in ('chat','plan') or intent=='plan' and self.actions is None:raise AssistantError('invalid_intent')
        if not ident(request_key) or not isinstance(text,str) or not text.strip() or len(text)>2000:raise AssistantError('invalid_question')
        with self.accounts.connect() as db:
            row=self._owned(db,owner,conversation_id)
            old=db.execute('SELECT * FROM assistant_turns WHERE conversation_id=? AND request_key=?',(conversation_id,request_key)).fetchone()
            if old:
                if old['question']!=text or old['intent']!=intent or bool(old['thinking'])!=thinking or old['image_signature']!=signature:raise AssistantError('request_content_changed',409)
                return self._turn(old,db)
            if expected_revision is not None and expected_revision!=row['revision']:raise AssistantError('settings_changed',409)
        if direct:
            if not self.generator.configured:raise AssistantError('model_unavailable',503)
            if not self.budget.available():raise AssistantError('daily_limit_reached',429)
        documents=self._documents(json.loads(row['notice_ids']),owner=owner)
        snapshot=self.profiles(owner) if row['use_profile'] else {}
        profile_version=snapshot.get('version') if snapshot.get('profile') else None
        sources=[{k:d[k] for k in ('key','title','href','fingerprint')} for d in documents]
        with self.accounts.connect() as db:
            db.execute('BEGIN IMMEDIATE');fresh=self._owned(db,owner,conversation_id)
            if fresh['revision']!=row['revision']:raise AssistantError('settings_changed',409)
            old=db.execute('SELECT * FROM assistant_turns WHERE conversation_id=? AND request_key=?',(conversation_id,request_key)).fetchone()
            if old:
                if old['question']!=text or old['intent']!=intent or bool(old['thinking'])!=thinking or old['image_signature']!=signature:raise AssistantError('request_content_changed',409)
                return self._turn(old,db)
            if db.execute("SELECT 1 FROM assistant_turns t JOIN assistant_conversations c ON c.id=t.conversation_id WHERE c.owner_id=? AND t.status IN ('queued','running')",(owner,)).fetchone():
                raise AssistantError('question_already_pending',409)
            if db.execute('SELECT count(*) FROM assistant_turns WHERE conversation_id=?',(conversation_id,)).fetchone()[0]>=100:
                raise AssistantError('message_capacity_start_new_conversation',409)
            key=uuid.uuid4().hex
            db.execute('INSERT INTO assistant_turns(id,conversation_id,request_key,question,status,revision,sources,profile_version,profile_dependent,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)',
                (key,conversation_id,request_key,text,'running' if direct else 'queued',fresh['revision'],json.dumps(sources,ensure_ascii=False),profile_version,int(bool(profile_version)),now()))
            db.execute('UPDATE assistant_turns SET intent=?,facts_snapshot=? WHERE id=?',(intent,fresh['facts'],key))
            db.execute('UPDATE assistant_turns SET thinking=?,image_signature=? WHERE id=?',(int(thinking),signature,key))
            try:image_store.store(db,owner,key,normalized)
            except image_store.ImageError as error:raise AssistantError(error.code,error.status) from None
            if direct:db.execute("UPDATE assistant_turns SET delivery='direct' WHERE id=?",(key,))
            db.execute('UPDATE assistant_conversations SET title=CASE WHEN title IN (?,?) THEN ? ELSE title END,updated_at=? WHERE id=?',
                       ('新对话','新的通知对话',text.strip()[:40],now(),conversation_id))
            result=db.execute('SELECT * FROM assistant_turns WHERE id=?',(key,)).fetchone()
        return {**self._turn(result),**({'_direct_created':True} if direct else {})}

    def begin_direct(self,owner,conversation_id,request_key,text,**settings):
        return self.send(owner,conversation_id,request_key,text,direct=True,**settings)

    def run_direct(self,owner,conversation_id,turn_id,on_delta,*,on_start=None):
        with self.gate(conversation_id),self.accounts.connect() as db:
            db.execute('BEGIN IMMEDIATE');self._owned(db,owner,conversation_id)
            turn=db.execute('SELECT t.*,c.owner_id,c.use_profile,c.notice_ids,c.facts FROM assistant_turns t JOIN assistant_conversations c ON c.id=t.conversation_id WHERE t.id=? AND t.conversation_id=? AND c.owner_id=?',(turn_id,conversation_id,owner)).fetchone()
            if turn is None:raise AssistantError('conversation_not_found',404)
            if turn['status']!='running' or turn['delivery']!='direct' or turn['execution_started']:return False
            db.execute('UPDATE assistant_turns SET execution_started=1 WHERE id=?',(turn_id,))
        if on_start:on_start()
        self._run(turn,on_delta=on_delta)
        return True

    def turn(self,owner,conversation_id,turn_id):
        with self.accounts.connect() as db:
            self._owned(db,owner,conversation_id)
            row=db.execute('SELECT * FROM assistant_turns WHERE id=? AND conversation_id=?',(turn_id,conversation_id)).fetchone()
            if row is None:raise AssistantError('conversation_not_found',404)
            return self._turn(row)

    def interrupt_direct(self,owner,conversation_id,turn_id):
        with self.gate(conversation_id),self.accounts.connect() as db:
            self._owned(db,owner,conversation_id)
            db.execute("UPDATE assistant_turns SET status='interrupted',reason='cancelled_may_have_been_sent' WHERE id=? AND conversation_id=? AND status='running'",(turn_id,conversation_id))

    def source_status(self,keys,owner=None):
        if not isinstance(keys,list) or len(keys)>5 or any(not isinstance(k,str) or len(k)>120 for k in keys):raise AssistantError('invalid_notice_selection')
        items=[]
        for key in keys:
            try:
                document=self._resolve(key,owner)
                items.append(dict(key=key,state='available',fingerprint=hashlib.sha256(document['text'].encode('utf-8')).hexdigest()))
            except ValueError:items.append(dict(key=key,state='unavailable',fingerprint=None))
            except (OSError,sqlite3.Error) as error:items.append(dict(key=key,state='unavailable' if getattr(error,'code',None)==404 else 'temporary',fingerprint=None))
        return {'items':items}

    def _dispatch(self,turn,send,request_id=None):
        # Serialize consent/revocation with the very short dispatch handoff,
        # not with the whole network wait. SQLite serializes other API owners.
        with ThreadPoolExecutor(max_workers=1) as executor, ExitStack() as request:
            with self.gate(turn['conversation_id']),self.accounts.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                chat=self._owned(db,turn['owner_id'],turn['conversation_id'])
                latest=db.execute('SELECT * FROM assistant_turns WHERE id=?',(turn['id'],)).fetchone()
                if latest is None or latest['status']!='running' or chat['revision']!=turn['revision']:
                    raise AssistantError('settings_changed',409)
                if turn['profile_version'] and self.profiles(turn['owner_id']).get('version')!=turn['profile_version']:
                    raise AssistantError('profile_version_changed',409)
                request.enter_context(self.budget.request(request_id or turn['id'],concurrent=turn['delivery']=='direct'))
                db.execute('UPDATE assistant_turns SET dispatched_at=? WHERE id=?',(now(),turn['id']))
                future=executor.submit(send)
            return future.result()

    def _finish(self,turn,status,*,answer=None,reason=None,dependent=None):
        with self.accounts.connect() as db:
            db.execute('UPDATE assistant_turns SET status=?,answer=?,reason=?,profile_dependent=? WHERE id=? AND status=? AND EXISTS(SELECT 1 FROM assistant_conversations c WHERE c.id=conversation_id AND c.revision=?)',
                (status,json.dumps(answer,ensure_ascii=False) if answer else None,reason,
                 turn['profile_dependent'] if dependent is None else int(dependent),turn['id'],'running',turn['revision']))

    def drain_once(self):
        if not self.generator.configured or not self.budget.available():return False
        try:
            with self.budget.work_slot():return self._drain()
        except BudgetRefused:return False

    def _drain(self):
        with self.accounts.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            turn=db.execute("SELECT t.*,c.owner_id,c.use_profile,c.notice_ids,c.facts FROM assistant_turns t JOIN assistant_conversations c ON c.id=t.conversation_id WHERE t.status='queued' ORDER BY t.seq LIMIT 1").fetchone()
            if turn is None:return False
            db.execute("UPDATE assistant_turns SET status='running' WHERE id=?",(turn['id'],))
        return self._run(turn)

    def _run(self,turn,*,on_delta=None):
        partial=[]
        try:
            documents=self._documents([d['key'] for d in json.loads(turn['sources'])],owner=turn['owner_id'])
            if [d['fingerprint'] for d in documents]!=[d['fingerprint'] for d in json.loads(turn['sources'])]:
                self._finish(turn,'interrupted',reason='notice_version_changed');return True
            snapshot=self.profiles(turn['owner_id']) if turn['use_profile'] else {}
            if snapshot.get('version')!=turn['profile_version']:
                self._finish(turn,'interrupted',reason='profile_version_changed');return True
            with self.accounts.connect() as db:
                fresh=self._owned(db,turn['owner_id'],turn['conversation_id'])
                active=db.execute('SELECT status FROM assistant_turns WHERE id=?',(turn['id'],)).fetchone()
                if fresh['revision']!=turn['revision'] or active is None or active['status']!='running':return True
                previous=db.execute("SELECT * FROM assistant_turns WHERE conversation_id=? AND seq<? AND status='finished' ORDER BY seq DESC LIMIT 12",(turn['conversation_id'],turn['seq'])).fetchall()
                current_images=image_store.context(db,turn['id']) if turn['intent']!='plan' else []
                previous_image_counts={old['id']:db.execute('SELECT count(*) FROM assistant_images WHERE turn_id=?',(old['id'],)).fetchone()[0] for old in previous}
            history=[];chars=0;dependent=bool(turn['profile_version'])
            image_remaining=6-len(current_images) if turn['intent']!='plan' else 0
            current_sources={d['key']:d['fingerprint'] for d in documents}
            for old in previous:
                if json.loads(old['facts_snapshot'])!=json.loads(turn['facts_snapshot']):continue
                if old['profile_dependent'] and (not turn['use_profile'] or old['profile_version']!=turn['profile_version']):continue
                old_sources=json.loads(old['sources'])
                if any(current_sources.get(source['key'])!=source['fingerprint'] for source in old_sources):continue
                reply=json.loads(old['answer'])
                entry={'question':old['question'],'answer':[p['text'] for p in reply['paragraphs']],'sources':old_sources}
                size=len(json.dumps(entry,ensure_ascii=False))
                if chars+size>12000:break
                image_count=previous_image_counts[old['id']]
                take=min(image_remaining,image_count)
                included=[]
                if take:
                    with self.accounts.connect() as db:included=image_store.context(db,old['id'],limit=take)
                image_remaining-=len(included)
                entry['images']=included
                if len(included)<image_count:
                    entry['images_omitted']=image_count-len(included)
                    entry['question']+=f"\n[已省略 {entry['images_omitted']} 张较早的历史图片；需要时请用户重新提供。]"
                chars+=size;history.insert(0,entry);dependent|=bool(old['profile_dependent'])
            profile=snapshot.get('profile')
            if profile:
                profile={k:v for k,v in profile.items() if k in ('goals','ideas','strengths','focus','interests','needs','avoid','evaluation')}
                if isinstance(profile.get('evaluation'),dict):profile['evaluation']={k:v for k,v in profile['evaluation'].items() if k in ('skill_level','weekly_hours','school','college','graduation_year','priority','weights')}
            ratings=[]
            if profile:
                from app.personal.scoring import DIMENSIONS,PRESETS
                from app.personal.initial_rating import basic_rating
                evaluation=profile.get('evaluation',{});priority=evaluation.get('priority','balanced')
                weights=(evaluation.get('weights') if priority=='balanced' else None) or dict(zip(DIMENSIONS,PRESETS[priority]))
                for document in documents:
                    match=next((m for m in snapshot.get('matches',[]) if m.get('key')==document['key'] or m.get('url')==document.get('url')),None)
                    rating=match.get('rating') if match and isinstance(match.get('rating'),dict) else basic_rating(None,{'title':document['title']})
                    dimensions=[{k:d.get(k) for k in ('id','score','reason','basis')} for d in rating.get('dimensions',[])[:6]]
                    for dimension in dimensions:
                        if isinstance(dimension.get('reason'),str):dimension['reason']=public_text(dimension['reason'])[:300]
                    known=[d for d in dimensions if type(d.get('score')) in (int,float) and 0<=d['score']<=5 and weights.get(d.get('id'),0)>0]
                    score=math.floor(sum(max(1,d['score'])*weights[d['id']] for d in known)/sum(weights[d['id']] for d in known)*10+.5)/10 if known else None
                    ratings.append(dict(notice_id=document['key'],method=rating.get('method'),status=rating.get('status'),
                        dimensions=dimensions,display_score=score,weights=weights,
                        scope='本人已保存的分项参考，可能基于先前原文' if match else '没有本人分项，提供通用标题初评',
                        qualification_note='评分是参考；初评属于预估，不授予资格或政策效力。'))
            facts=json.loads(turn['facts_snapshot'])
            context={'question':turn['question'],'notices':documents,'history':history,'profile':profile,'rating_references':ratings,'facts':facts,
                     'images':current_images,'thinking':bool(turn['thinking']),
                     'as_of':datetime.now(ZoneInfo('Asia/Shanghai')).date().isoformat()}
            if turn['intent']=='plan':
                answer=self.generator.generate_plan(context,turn['id'],lambda name,args:self._tool(turn,documents,name,args),dispatch=lambda send,key:self._dispatch(turn,send,key))
            elif turn['delivery']=='direct' and not documents:
                def emit(text):
                    with self.gate(turn['conversation_id']),self.accounts.connect() as db:
                        chat=self._owned(db,turn['owner_id'],turn['conversation_id'])
                        current=db.execute('SELECT status FROM assistant_turns WHERE id=?',(turn['id'],)).fetchone()
                        if chat['revision']!=turn['revision'] or current is None or current['status']!='running':raise AssistantError('settings_changed',409)
                        if turn['profile_version'] and self.profiles(turn['owner_id']).get('version')!=turn['profile_version']:raise AssistantError('profile_version_changed',409)
                        partial.append(text)
                        if on_delta:on_delta(text)
                answer=self.generator.generate_text(context,turn['id'],on_delta=emit,dispatch=lambda send:self._dispatch(turn,send))
            else:answer=self.generator.generate(context,turn['id'],dispatch=lambda send:self._dispatch(turn,send))
            self._finish(turn,'finished',answer=answer,dependent=dependent)
        except BudgetRefused as error:
            direct=turn['delivery']=='direct'
            self._finish(turn,'interrupted' if error.code=='duplicate' else 'failed' if direct else 'queued',reason='uncertain_request' if error.code=='duplicate' else 'daily_limit_reached' if direct and error.code=='budget' else error.code)
        except AssistantError as error:
            self._finish(turn,'interrupted',reason=error.code)
        except urllib.error.HTTPError as error:
            self._finish(turn,'failed',reason={401:'model_credentials',403:'model_credentials',402:'model_balance',429:'model_rate_limited',408:'model_timeout',504:'model_timeout'}.get(error.code,'model_request_failed'))
        except (urllib.error.URLError,TimeoutError,socket.timeout):
            self._finish(turn,'failed',reason='model_network_error')
        except Exception as error:
            stage=getattr(error,'stage',None)
            self._finish(turn,'failed',reason='model_output_truncated' if stage=='truncated' else 'model_invalid_response' if isinstance(error,(ValueError,UnicodeError)) or stage in ('structure','json') else 'answer_failed_no_automatic_retry')
        finally:
            if partial:
                with self.gate(turn['conversation_id']),self.accounts.connect() as db:
                    # Explicit stop preserves already generated text, while a
                    # source/profile/facts revocation must not restore old data.
                    chat=db.execute('SELECT revision FROM assistant_conversations WHERE id=?',(turn['conversation_id'],)).fetchone()
                    profile_valid=not turn['profile_version'] or self.profiles(turn['owner_id']).get('version')==turn['profile_version']
                    if chat and chat['revision']==turn['revision'] and profile_valid:
                        answer={'paragraphs':[dict(kind='message',text=''.join(partial),citations=[])]}
                        db.execute("UPDATE assistant_turns SET answer=? WHERE id=? AND status='interrupted' AND reason='cancelled_may_have_been_sent'",(json.dumps(answer,ensure_ascii=False),turn['id']))
        return True

    def _tool(self,turn,documents,name,args):
        with self.gate(turn['conversation_id']),self.accounts.connect() as db:
            chat=self._owned(db,turn['owner_id'],turn['conversation_id'])
            current=db.execute('SELECT status FROM assistant_turns WHERE id=?',(turn['id'],)).fetchone()
            if chat['revision']!=turn['revision'] or current is None or current['status']!='running':raise AssistantError('settings_changed',409)
            if name=='read_selected_notices':return {'notices':[{k:d.get(k) for k in ('key','title','text','complete','gaps')} for d in documents]}
            if name=='check_conditions':return {'checks':[evaluate(d,json.loads(turn['facts'])) for d in documents]}
        if name=='propose_plan':
            binding=dict(conversation_id=turn['conversation_id'],revision=turn['revision'],use_profile=bool(turn['use_profile']),profile_version=turn['profile_version'],turn_id=turn['id'])
            with self.gate(turn['conversation_id']):
                draft=self.actions.propose(turn['owner_id'],dict(title=args['title'],tasks=args['tasks'],notice_ids=json.loads(turn['notice_ids']),facts=json.loads(turn['facts'])),context=binding,expected_sources=json.loads(turn['sources']))
            return {'draft_id':draft['id']}
        raise AssistantError('invalid_tool')

    def recover(self):
        with self.accounts.connect() as db:
            db.execute("UPDATE assistant_turns SET status='interrupted',reason='uncertain_after_restart' WHERE status='running'")
            db.execute("UPDATE assistant_turns SET status='interrupted',reason='legacy_queue_cancelled' WHERE status='queued'")

    def start(self):
        if self.thread and self.thread.is_alive():return
        self.owner=exclusive_worker(self.accounts.path.with_suffix('.assistant.lock'));self.owner.__enter__()
        self.recover();self.stopped.clear()
        def work():
            try:
                while not self.stopped.is_set():
                    try:ran=self.drain_once()
                    except Exception:ran=False
                    if not ran:self.stopped.wait(1)
            finally:
                self.owner.__exit__(None,None,None)
        self.thread=threading.Thread(target=work,name='campuspilot-assistant',daemon=True);self.thread.start()

    def stop(self):
        self.stopped.set()
        if self.thread:self.thread.join(timeout=130)
