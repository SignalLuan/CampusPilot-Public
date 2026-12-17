import json
import uuid
import pytest
from test_assistant import setup_assistant,question


@pytest.mark.parametrize('action',['cancel','delete','profile_off'])
def test_revocation_winning_before_dispatch_prevents_transport_and_charge(tmp_path,action):
    service,(a,_),_,sent,budget=setup_assistant(tmp_path,profiles=lambda _:{'version':'v1','profile':{'goals':'private'}})
    chat=service.create(a,['reference:a'])
    service.update(a,chat['id'],{'use_profile':True})
    question(service,a,chat)
    original=service.generator.generate
    def interleave(*args,**kwargs):
        if action=='profile_off':service.update(a,chat['id'],{'use_profile':False})
        elif action=='delete':service.delete(a,chat['id'])
        else:service.cancel(a,chat['id'])
        return original(*args,**kwargs)
    service.generator.generate=interleave
    assert service.drain_once()
    assert not sent and budget.stats()['used']==0


def test_new_selection_does_not_send_previous_source_conclusions(tmp_path):
    def response(_):return b'{"paragraphs":[{"kind":"advice","text":"OLD_ANSWER_SENTINEL","citations":[]}]}'
    service,(a,_),_,sent,_=setup_assistant(tmp_path,transport=response)
    chat=service.create(a,['reference:a']);question(service,a,chat);service.drain_once()
    service.update(a,chat['id'],{'notice_ids':['reference:b']})
    question(service,a,chat,text='What about this notice?');service.drain_once()
    assert 'OLD_ANSWER_SENTINEL' not in json.dumps(sent[-1])


def test_send_rejects_settings_changed_in_another_tab(tmp_path):
    from app.assistant.service import AssistantError
    service,(a,_),_,sent,budget=setup_assistant(tmp_path)
    old=service.create(a,['reference:a'])
    service.update(a,old['id'],{'use_profile':True})
    with pytest.raises(AssistantError) as caught:
        service.send(a,old['id'],uuid.uuid4().hex,'Question',expected_revision=old['revision'])
    assert caught.value.code=='settings_changed' and not sent and budget.stats()['used']==0


def test_history_uses_bounded_cursor_pages(tmp_path):
    service,(a,_),_,_,_=setup_assistant(tmp_path)
    chat=service.create(a,['reference:a'])
    for index in range(21):
        question(service,a,chat,text=f'Question {index}')
        service.cancel(a,chat['id'])
    recent=service.get(a,chat['id'])
    assert len(recent['turns'])==20 and recent['has_more']
    earlier=service.get(a,chat['id'],before=recent['next_before'])
    assert len(earlier['turns'])==1 and earlier['turns'][0]['text']=='Question 0' and not earlier['has_more']


def test_personal_score_and_current_date_are_supplied_only_with_explicit_profile_use(tmp_path):
    snapshot={'version':'v1','profile':{'goals':'practice'},'matches':[{'key':'reference:a','rating':{'method':'estimate','dimensions':[{'id':'growth','score':4,'reason':'SCORE_REFERENCE_SENTINEL'}]}}]}
    service,(a,_),_,sent,_=setup_assistant(tmp_path,profiles=lambda _:snapshot)
    chat=service.create(a,['reference:a']);question(service,a,chat);service.drain_once()
    assert 'SCORE_REFERENCE_SENTINEL' not in json.dumps(sent[-1])
    service.update(a,chat['id'],{'use_profile':True});question(service,a,chat);service.drain_once()
    context=json.loads(sent[-1]['messages'][-1]['content'])
    assert 'SCORE_REFERENCE_SENTINEL' in json.dumps(context) and context['as_of']


def test_source_status_keeps_each_old_source_separate_after_removal_or_failure(tmp_path):
    service,_,documents,_,_=setup_assistant(tmp_path)
    original=service.resolve
    def resolve(key):
        if key=='reference:b':raise OSError('synthetic temporary failure')
        return original(key)
    service.resolve=resolve
    del documents['reference:c']
    result=service.source_status(['reference:a','reference:b','reference:c'])['items']
    assert [r['state'] for r in result]==['available','temporary','unavailable']
    assert len(result[0]['fingerprint'])==64 and result[1]['fingerprint'] is None
def test_cleared_condition_facts_remove_dependent_history(tmp_path):
    import json
    service,(owner,_),_,sent,_=setup_assistant(tmp_path)
    chat=service.create(owner,['reference:a'])
    chat=service.update(owner,chat['id'],{'facts':{'cet4_score':425}})
    question(service,owner,chat);service.drain_once()
    assert json.loads(sent[-1]['messages'][-1]['content'])['facts']=={'cet4_score':425}
    chat=service.update(owner,chat['id'],{'facts':{}})
    question(service,owner,chat,text='Now compare without my conditions');service.drain_once()
    context=json.loads(sent[-1]['messages'][-1]['content'])
    assert context['facts']=={} and context['history']==[]
