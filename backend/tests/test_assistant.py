"""Private notice conversations, using real persistence and a synthetic transport."""
import json
import uuid

import pytest

from app.accounts.service import AccountService
from app.model_budget import ModelBudget


def setup_assistant(tmp_path, *, limit=20, transport=None, profiles=None):
    from app.assistant.service import AssistantService
    from app.assistant.generator import AssistantGenerator
    from app.importing.activity import ActivityGenerator
    accounts=AccountService(tmp_path/'accounts.sqlite3')
    owners=['a'*32,'b'*32]
    with accounts.connect() as db:
        for index,owner in enumerate(owners):
            db.execute('INSERT INTO users(id,username,password_hash) VALUES(?,?,?)',(owner,f'synthetic-{index}','unused-synthetic-hash'))
    documents={f'reference:{name}':dict(key=f'reference:{name}',title=f'Workshop {name}',text=f'Workshop {name}: registration closes November 30.',
        href='/opportunities/'+name,url='https://example.edu.cn/'+name,complete=False) for name in ('a','b','c','d','e','f')}
    sent=[]
    def send(request):
        payload=json.loads(request.data);sent.append(payload)
        if transport:return transport(payload)
        materials=json.loads(payload['messages'][-1]['content'])['notices']
        return json.dumps({'paragraphs':[{'kind':'fact','text':'Registration closes November 30.',
            'citations':[materials[0]['units'][0]['id']]}]}).encode()
    budget=ModelBudget(tmp_path/'budget.sqlite3',limit=limit)
    generator=AssistantGenerator(ActivityGenerator(api_key='synthetic-not-real',transport=send),budget)
    def resolve(key):
        if key not in documents:raise ValueError('notice_unavailable')
        return documents[key].copy()
    service=AssistantService(accounts,resolve,generator,budget,profiles=profiles)
    return service,owners,documents,sent,budget


def question(service,owner,conversation,text='What is the deadline?',request_id=None):
    return service.send(owner,conversation['id'],request_id or uuid.uuid4().hex,text)


def test_conversations_are_owned_and_selection_does_not_modify_favorites(tmp_path):
    from app.assistant.service import AssistantError
    service,(a,b),_,_,_=setup_assistant(tmp_path)
    chat=service.create(a,['reference:a','reference:b'])
    assert service.list(b)==[] and service.get(a,chat['id'])['notice_ids']==['reference:a','reference:b']
    for operation in (lambda:service.get(b,chat['id']),lambda:service.update(b,chat['id'],{'title':'stolen'}),lambda:service.delete(b,chat['id'])):
        with pytest.raises(AssistantError) as caught:operation()
        assert caught.value.status==404
    assert service.accounts.favorites(a)=={'ids':[]}
    service.update(a,chat['id'],{'notice_ids':['reference:b'],'title':'Compare opportunities'})
    assert service.get(a,chat['id'])['title']=='Compare opportunities'
    service.delete(a,chat['id']);assert service.list(a)==[]


def test_send_deduplicates_and_returns_grounded_original_quotes(tmp_path):
    from app.assistant.service import AssistantError
    service,(a,_),_,sent,budget=setup_assistant(tmp_path)
    chat=service.create(a,['reference:a','reference:b']);token=uuid.uuid4().hex
    first=question(service,a,chat,request_id=token)
    second=question(service,a,chat,request_id=token)
    assert first['id']==second['id'] and len(service.get(a,chat['id'])['turns'])==1
    assert service.drain_once() and not service.drain_once()
    turn=service.get(a,chat['id'])['turns'][0]
    assert turn['status']=='finished' and len(sent)==1 and budget.stats()['used']==1
    citation=turn['answer']['paragraphs'][0]['citations'][0]
    assert citation['excerpt']=='Workshop a: registration closes November 30.'
    assert citation['href']=='/opportunities/a' and citation['notice_id']=='reference:a'
    with pytest.raises(AssistantError):question(service,a,chat,text='Changed content',request_id=token)


def test_exhausted_or_busy_budget_preserves_queue_and_no_request(tmp_path):
    service,(a,_),_,sent,budget=setup_assistant(tmp_path,limit=1)
    chat=service.create(a,['reference:a']);question(service,a,chat)
    with budget.work_slot():assert service.drain_once() is False
    assert service.get(a,chat['id'])['turns'][0]['status']=='queued' and not sent
    with budget.request('c'*32):pass
    assert service.drain_once() is False and not sent
    assert service.get(a,chat['id'])['wait_reason']=='budget'
    service.cancel(a,chat['id'])
    assert service.get(a,chat['id'])['turns'][0]['status']=='interrupted'


def test_profile_revocation_filters_direct_and_derived_history(tmp_path):
    private='PRIVATE_DIRECTION_SENTINEL'
    snapshot={'version':'v1','profile':{'goals':private}}
    def response(payload):
        return json.dumps({'paragraphs':[{'kind':'advice','text':private,'citations':[]}]}).encode()
    service,(a,_),_,sent,_=setup_assistant(tmp_path,transport=response,profiles=lambda _:snapshot)
    chat=service.create(a,['reference:a'])
    service.update(a,chat['id'],{'use_profile':True})
    question(service,a,chat);assert service.drain_once()
    assert private in json.dumps(sent[-1])
    service.update(a,chat['id'],{'use_profile':False})
    question(service,a,chat,text='Give a public checklist');assert service.drain_once()
    assert private not in json.dumps(sent[-1])
    assert service.get(a,chat['id'])['turns'][0]['answer']['paragraphs'][0]['text']==private


def test_delete_during_request_does_not_restore_a_conversation(tmp_path):
    holder={}
    def response(_):
        holder['service'].delete('a'*32,holder['chat']['id'])
        return b'{"paragraphs":[{"kind":"advice","text":"Prepare a checklist.","citations":[]}]}'
    service,(a,_),_,_,budget=setup_assistant(tmp_path,transport=response)
    chat=service.create(a,['reference:a']);holder.update(service=service,chat=chat)
    question(service,a,chat);assert service.drain_once()
    assert service.list(a)==[] and budget.stats()['used']==1


def test_invalid_citation_and_network_failure_are_terminal_without_auto_retry(tmp_path):
    def invalid(_):return b'{"paragraphs":[{"kind":"fact","text":"Invented claim.","citations":["missing-unit"]}]}'
    service,(a,_),_,sent,budget=setup_assistant(tmp_path,transport=invalid)
    chat=service.create(a,['reference:a']);question(service,a,chat)
    assert service.drain_once() and not service.drain_once()
    turn=service.get(a,chat['id'])['turns'][0]
    assert turn['status']=='failed' and turn['answer'] is None and len(sent)==1 and budget.stats()['used']==1


def test_limits_source_changes_and_empty_materials_do_not_spend(tmp_path):
    from app.assistant.service import AssistantError
    service,(a,_),documents,sent,budget=setup_assistant(tmp_path)
    with pytest.raises(AssistantError):service.create(a,list(documents))
    chat=service.create(a,[])
    service.update(a,chat['id'],{'notice_ids':['reference:a']})
    documents['reference:a']['text']='x'*6001
    with pytest.raises(AssistantError):question(service,a,chat)
    documents['reference:a']['text']='Old version'
    question(service,a,chat)
    documents['reference:a']['text']='New version'
    assert service.drain_once()
    assert service.get(a,chat['id'])['turns'][0]['status']=='interrupted'
    assert not sent and budget.stats()['used']==0


def test_restart_recovers_queued_but_not_uncertain_running(tmp_path):
    service,(a,_),_,sent,budget=setup_assistant(tmp_path)
    chat=service.create(a,['reference:a']);turn=question(service,a,chat)
    with service.accounts.connect() as db:
        db.execute("UPDATE assistant_turns SET status='running' WHERE id=?",(turn['id'],))
    service.recover()
    assert service.get(a,chat['id'])['turns'][0]['status']=='interrupted'
    assert not service.drain_once() and not sent
