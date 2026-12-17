import hashlib
import json
import re
import uuid
from contextlib import ExitStack,nullcontext
from datetime import date,datetime,timedelta,timezone
from app.eligibility.rules import evaluate,validate_facts

def ident(value):return isinstance(value,str) and re.fullmatch(r'[a-f0-9]{32}',value)
def fingerprint(document):return hashlib.sha256(document['text'].encode()).hexdigest()

class ActionError(ValueError):
    def __init__(self,code,status=422):self.code,self.status=code,status;super().__init__(code)

class ActionService:
    def __init__(self,accounts,resolver,*,clock=None,profiles=None,profile_lock=None):
        self.accounts,self.resolve=accounts,resolver
        self.clock=clock or (lambda:datetime.now(timezone.utc).isoformat())
        self.profiles=profiles or (lambda _:dict(version=None))
        self.profile_lock=profile_lock or (lambda _:nullcontext())
        with accounts.connect() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS action_drafts(
              id TEXT PRIMARY KEY,owner_id TEXT NOT NULL REFERENCES users(id),status TEXT NOT NULL,
              revision INTEGER NOT NULL,payload TEXT NOT NULL,sources TEXT NOT NULL,context TEXT NOT NULL,
              expires_at TEXT NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,project_id TEXT);
            CREATE TABLE IF NOT EXISTS action_projects(
              id TEXT PRIMARY KEY,owner_id TEXT NOT NULL REFERENCES users(id),draft_id TEXT UNIQUE NOT NULL,
              title TEXT NOT NULL,sources TEXT NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS action_tasks(
              id TEXT PRIMARY KEY,owner_id TEXT NOT NULL REFERENCES users(id),
              project_id TEXT NOT NULL REFERENCES action_projects(id) ON DELETE CASCADE,
              title TEXT NOT NULL,notes TEXT NOT NULL,due_date TEXT,due_kind TEXT NOT NULL,
              done INTEGER NOT NULL DEFAULT 0,position INTEGER NOT NULL,revision INTEGER NOT NULL DEFAULT 1);
            CREATE INDEX IF NOT EXISTS action_owner ON action_drafts(owner_id,created_at);
            ''')

    def _documents(self,keys,*,allow_empty=False,owner=None):
        if not isinstance(keys,list) or not (0 if allow_empty else 1)<=len(keys)<=5 or any(not isinstance(k,str) for k in keys) or len(set(keys))!=len(keys):raise ActionError('invalid_selection')
        docs=[]
        for key in keys:
            if not isinstance(key,str) or not re.fullmatch(r'(?:reference:[A-Za-z0-9_-]{1,100}|(?:collected|imported):[a-f0-9]{32})',key):raise ActionError('invalid_selection')
            try:doc=self.resolve.for_owner(key,owner) if key.startswith('imported:') else self.resolve(key)
            except (OSError,ValueError,KeyError):raise ActionError('source_unavailable',409) from None
            if not isinstance(doc.get('text'),str) or not doc['text'].strip() or len(doc['text'])>6000:raise ActionError('source_unavailable',409)
            docs.append({**doc,'fingerprint':fingerprint(doc)})
        return docs

    @staticmethod
    def _tasks(value):
        if not isinstance(value,list) or not 1<=len(value)<=20:raise ActionError('invalid_tasks')
        tasks=[]
        for task in value:
            if not isinstance(task,dict) or set(task)-{'title','notes','due_date'}:raise ActionError('invalid_tasks')
            title=task.get('title');notes=task.get('notes','');due=task.get('due_date')
            if not isinstance(title,str) or not title.strip() or len(title)>200 or not isinstance(notes,str) or len(notes)>2000:raise ActionError('invalid_tasks')
            if due is not None:
                try:
                    if not isinstance(due,str) or len(due)!=10:raise ValueError()
                    date.fromisoformat(due)
                except ValueError:raise ActionError('invalid_due_date') from None
            tasks.append(dict(title=title.strip(),notes=notes,due_date=due,due_kind='personal' if due else 'unset'))
        return tasks

    def _payload(self,value,owner=None):
        if not isinstance(value,dict) or set(value)-{'title','notice_ids','facts','tasks'}:raise ActionError('invalid_draft')
        title=value.get('title')
        if not isinstance(title,str) or not title.strip() or len(title)>200:raise ActionError('invalid_draft')
        try:facts=validate_facts(value.get('facts',{}))
        except ValueError:raise ActionError('invalid_facts') from None
        docs=self._documents(value.get('notice_ids',[]),allow_empty=True,owner=owner)
        tasks=self._tasks(value.get('tasks'))
        day=datetime.fromisoformat(self.clock()).astimezone(__import__('zoneinfo').ZoneInfo('Asia/Shanghai')).date().isoformat()
        return dict(title=title.strip(),notice_ids=[d['key'] for d in docs],facts=facts,tasks=tasks,
                    checks=[evaluate(d,facts,as_of=day) for d in docs]),docs

    def _owned(self,db,table,owner,key):
        if table not in ('action_drafts','action_projects','action_tasks') or not ident(key):raise ActionError('action_not_found',404)
        row=db.execute(f'SELECT * FROM {table} WHERE id=? AND owner_id=?',(key,owner)).fetchone()
        if row is None:raise ActionError('action_not_found',404)
        return row

    @staticmethod
    def _draft(row):
        return dict(id=row['id'],status=row['status'],revision=row['revision'],**json.loads(row['payload']),
            sources=json.loads(row['sources']),context=json.loads(row['context']),expires_at=row['expires_at'],
            created_at=row['created_at'],updated_at=row['updated_at'],project_id=row['project_id'])

    def draft(self,owner,key):
        with self.accounts.connect() as db:return self._present_draft(db,owner,self._owned(db,'action_drafts',owner,key))

    def _present_draft(self,db,owner,row):
        result=self._draft(row);reason=None
        if row['status']=='pending':
            try:
                self._pending(row,row['revision'])
                self._context(db,owner,json.loads(row['context']))
            except ActionError as error:reason=error.code
            except (KeyError,TypeError):reason='draft_context_changed'
        return {**result,'blocked_reason':reason}

    def drafts(self,owner):
        with self.accounts.connect() as db:return [self._present_draft(db,owner,r) for r in db.execute('SELECT * FROM action_drafts WHERE owner_id=? ORDER BY created_at DESC LIMIT 20',(owner,))]

    def _context(self,db,owner,context,*,proposing=False):
        if not context:return
        row=db.execute('SELECT owner_id,revision,use_profile FROM assistant_conversations WHERE id=?',(context['conversation_id'],)).fetchone()
        if row is None or row['owner_id']!=owner or row['revision']!=context['revision']:raise ActionError('draft_context_changed',409)
        if bool(row['use_profile'])!=context['use_profile']:raise ActionError('draft_context_changed',409)
        if context['use_profile'] and self.profiles(owner).get('version')!=context['profile_version']:raise ActionError('draft_context_changed',409)
        turn=db.execute('SELECT status FROM assistant_turns WHERE id=? AND conversation_id=?',(context['turn_id'],context['conversation_id'])).fetchone()
        if turn is None or turn['status']!=('running' if proposing else 'finished'):raise ActionError('draft_context_changed',409)

    def propose(self,owner,value,*,context=None,expected_sources=None):
        payload,docs=self._payload(value,owner=owner);key=uuid.uuid4().hex;stamp=self.clock()
        context=context or {}
        sources=[{k:d[k] for k in ('key','title','href','fingerprint')} for d in docs]
        if expected_sources is not None and sources!=expected_sources:raise ActionError('draft_sources_changed',409)
        expires=(datetime.fromisoformat(stamp)+timedelta(days=1)).isoformat()
        with self.profile_lock(owner),self.accounts.connect() as db:
            db.execute('BEGIN IMMEDIATE');self._context(db,owner,context,proposing=True)
            if db.execute('SELECT count(*) FROM action_drafts WHERE owner_id=?',(owner,)).fetchone()[0]>=100:raise ActionError('draft_capacity',409)
            db.execute('INSERT INTO action_drafts VALUES(?,?,?,?,?,?,?,?,?,?,?)',(key,owner,'pending',1,json.dumps(payload,ensure_ascii=False),json.dumps(sources,ensure_ascii=False),json.dumps(context),expires,stamp,stamp,None))
        return self.draft(owner,key)

    def edit(self,owner,key,changes,revision):
        if not isinstance(changes,dict) or not changes or set(changes)-{'title','tasks','facts'}:raise ActionError('invalid_draft')
        old=self.draft(owner,key)
        value={k:old[k] for k in ('title','notice_ids','facts','tasks')}
        value['tasks']=[{k:t[k] for k in ('title','notes','due_date')} for t in value['tasks']]
        value.update(changes);payload,docs=self._payload(value,owner=owner)
        if [d['fingerprint'] for d in docs]!=[d['fingerprint'] for d in old['sources']]:raise ActionError('draft_sources_changed',409)
        with self.accounts.connect() as db:
            db.execute('BEGIN IMMEDIATE');row=self._owned(db,'action_drafts',owner,key);self._pending(row,revision)
            db.execute('UPDATE action_drafts SET payload=?,revision=revision+1,updated_at=? WHERE id=?',(json.dumps(payload,ensure_ascii=False),self.clock(),key))
        return self.draft(owner,key)

    def _pending(self,row,revision,*,check_expiry=True):
        if type(revision) is not int or row['revision']!=revision:raise ActionError('draft_revision_changed',409)
        if row['status']!='pending':raise ActionError('draft_not_pending',409)
        if check_expiry and datetime.fromisoformat(row['expires_at'])<=datetime.fromisoformat(self.clock()):raise ActionError('draft_expired',409)

    def cancel(self,owner,key,revision):
        with self.accounts.connect() as db:
            db.execute('BEGIN IMMEDIATE');row=self._owned(db,'action_drafts',owner,key)
            if row['status']=='cancelled':
                if type(revision) is not int or revision not in (row['revision']-1,row['revision']):raise ActionError('draft_revision_changed',409)
            else:
                self._pending(row,revision,check_expiry=False)
                db.execute("UPDATE action_drafts SET status='cancelled',revision=revision+1,updated_at=? WHERE id=?",(self.clock(),key))
        return self.draft(owner,key)

    def confirm(self,owner,key,revision):
        with self.profile_lock(owner),self.accounts.connect() as db:
            db.execute('BEGIN IMMEDIATE');row=self._owned(db,'action_drafts',owner,key)
            if row['status']=='confirmed':
                if type(revision) is not int or revision!=row['revision']-1:raise ActionError('draft_revision_changed',409)
                project=row['project_id']
            else:
                self._pending(row,revision);self._context(db,owner,json.loads(row['context']))
                payload=json.loads(row['payload']);docs=self._documents(payload['notice_ids'],allow_empty=True,owner=owner)
                if [d['fingerprint'] for d in docs]!=[d['fingerprint'] for d in json.loads(row['sources'])]:raise ActionError('draft_sources_changed',409)
                day=datetime.fromisoformat(self.clock()).astimezone(__import__('zoneinfo').ZoneInfo('Asia/Shanghai')).date().isoformat()
                current_checks=[evaluate(d,payload['facts'],as_of=day) for d in docs]
                def verdicts(results):return [(r['status'],[(c['field'],c['operator'],c['expected'],c['status']) for c in r['checks']]) for r in results]
                if verdicts(current_checks)!=verdicts(payload['checks']):raise ActionError('draft_conditions_changed',409)
                self._context(db,owner,json.loads(row['context']))
                project=uuid.uuid4().hex;stamp=self.clock()
                if db.execute('SELECT count(*) FROM action_projects WHERE owner_id=?',(owner,)).fetchone()[0]>=100:raise ActionError('project_capacity',409)
                db.execute('INSERT INTO action_projects VALUES(?,?,?,?,?,?,?)',(project,owner,key,payload['title'],row['sources'],stamp,stamp))
                for index,task in enumerate(payload['tasks']):
                    db.execute('INSERT INTO action_tasks VALUES(?,?,?,?,?,?,?,?,?,?)',(uuid.uuid4().hex,owner,project,task['title'],task['notes'],task['due_date'],task['due_kind'],0,index,1))
                db.execute("UPDATE action_drafts SET status='confirmed',revision=revision+1,updated_at=?,project_id=? WHERE id=?",(stamp,project,key))
        return self.project(owner,project)

    def projects(self,owner):
        with self.accounts.connect() as db:
            rows=db.execute('SELECT p.*,count(t.id) AS task_count,coalesce(sum(t.done),0) AS done_count FROM action_projects p LEFT JOIN action_tasks t ON t.project_id=p.id AND t.owner_id=p.owner_id WHERE p.owner_id=? GROUP BY p.id ORDER BY p.created_at DESC LIMIT 100',(owner,)).fetchall()
            return [dict(id=r['id'],title=r['title'],sources=json.loads(r['sources']),created_at=r['created_at'],task_count=r['task_count'],done_count=r['done_count']) for r in rows]

    def project(self,owner,key):
        with self.accounts.connect() as db:
            row=self._owned(db,'action_projects',owner,key)
            return dict(id=row['id'],title=row['title'],sources=json.loads(row['sources']),created_at=row['created_at'],
                        tasks=[self._task(r) for r in db.execute('SELECT * FROM action_tasks WHERE owner_id=? AND project_id=? ORDER BY position',(owner,key))])

    @staticmethod
    def _task(row):return dict(id=row['id'],title=row['title'],notes=row['notes'],due_date=row['due_date'],due_kind=row['due_kind'],done=bool(row['done']),revision=row['revision'])

    def update_task(self,owner,key,changes,revision):
        if not isinstance(changes,dict) or not changes or set(changes)-{'title','notes','due_date','done'}:raise ActionError('invalid_task')
        if 'done' in changes and type(changes['done']) is not bool:raise ActionError('invalid_task')
        with self.accounts.connect() as db:
            db.execute('BEGIN IMMEDIATE');row=self._owned(db,'action_tasks',owner,key)
            if type(revision) is not int or revision!=row['revision']:raise ActionError('task_revision_changed',409)
            value={k:row[k] for k in ('title','notes','due_date')};value.update({k:v for k,v in changes.items() if k!='done'})
            task=self._tasks([value])[0]
            db.execute('UPDATE action_tasks SET title=?,notes=?,due_date=?,due_kind=?,done=?,revision=revision+1 WHERE id=?',
                (task['title'],task['notes'],task['due_date'],task['due_kind'],int(changes.get('done',bool(row['done']))),key))
            return self._task(db.execute('SELECT * FROM action_tasks WHERE id=?',(key,)).fetchone())

    def delete_project(self,owner,key):
        with self.accounts.connect() as db:
            self._owned(db,'action_projects',owner,key);db.execute('DELETE FROM action_projects WHERE id=?',(key,))
