import hashlib
import sqlite3
import pytest
from app.accounts.service import AccountService
from app.actions.service import ActionService,ActionError

def setup_actions(tmp_path):
    accounts=AccountService(tmp_path/'accounts.sqlite3')
    a=accounts.register('action-a','abcdef',accounts.issue_invite())['id']
    b=accounts.register('action-b','abcdef',accounts.issue_invite())['id']
    text='仅限2027届本科生报名。报名截止2026年12月3日。'
    docs={'reference:a':dict(key='reference:a',title='合成训练营',text=text,complete=True,
        fingerprint=hashlib.sha256(text.encode()).hexdigest(),href='/opportunities/a')}
    service=ActionService(accounts,lambda key:docs[key],clock=lambda:'2026-11-30T12:00:00+08:00')
    return service,a,b,docs

def payload():return dict(title='参与准备',notice_ids=['reference:a'],facts={'graduation_year':2027,'education':'本科'},tasks=[dict(title='准备材料',notes='核对报名要求',due_date=None)])

def test_confirm_is_atomic_idempotent_and_owned(tmp_path):
    s,a,b,_=setup_actions(tmp_path);draft=s.propose(a,payload())
    assert s.projects(a)==[]
    with pytest.raises(ActionError) as error:s.confirm(b,draft['id'],draft['revision'])
    assert error.value.status==404
    result=s.confirm(a,draft['id'],draft['revision'])
    assert len(s.projects(a))==1 and len(result['tasks'])==1
    assert s.confirm(a,draft['id'],draft['revision'])['id']==result['id']
    task=result['tasks'][0]
    updated=s.update_task(a,task['id'],{'done':True},task['revision'])
    assert updated['done'] and s.project(a,result['id'])['tasks'][0]['done']
    assert s.projects(b)==[]

def test_cancel_stale_edit_and_changed_source_never_create_projects(tmp_path):
    s,a,_,docs=setup_actions(tmp_path);d=s.propose(a,payload())
    changed=s.edit(a,d['id'],{'title':'改名'},d['revision'])
    with pytest.raises(ActionError):s.confirm(a,d['id'],d['revision'])
    docs['reference:a']['text']+='新要求'
    with pytest.raises(ActionError):s.confirm(a,d['id'],changed['revision'])
    assert not s.projects(a)
    s.cancel(a,d['id'],changed['revision'])
    with pytest.raises(ActionError):s.confirm(a,d['id'],changed['revision']+1)

def test_expiry_and_task_count_are_enforced(tmp_path):
    s,a,_,_=setup_actions(tmp_path);d=s.propose(a,payload())
    s.clock=lambda:'2026-12-05T12:00:00+08:00'
    with pytest.raises(ActionError):s.confirm(a,d['id'],d['revision'])
    value=payload();value['tasks']*=21
    with pytest.raises(ActionError):s.propose(a,value)

def test_invalid_payloads_cannot_supply_owner_or_external_sources(tmp_path):
    s,a,_,_=setup_actions(tmp_path)
    for extra in ({'owner_id':'b'},{'notice_ids':['https://evil.invalid']},{'tasks':[{'title':'x','due_date':'2026-02-31'}]}):
        with pytest.raises(ActionError):s.propose(a,{**payload(),**extra})

def test_concurrent_confirmation_creates_exactly_one_project(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    import threading
    s,a,_,_=setup_actions(tmp_path);d=s.propose(a,payload());barrier=threading.Barrier(2)
    def confirm():barrier.wait();return s.confirm(a,d['id'],d['revision'])['id']
    with ThreadPoolExecutor(max_workers=2) as executor:results=list(executor.map(lambda _:confirm(),range(2)))
    assert results[0]==results[1] and len(s.projects(a))==1
