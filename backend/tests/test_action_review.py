import hashlib
import pytest
from app.eligibility.rules import evaluate
from app.actions.service import ActionError
from test_actions import setup_actions,payload

def doc(text,**extra):return dict(key='reference:a',title='Notice',text=text,complete=True,href='/opportunities/a',fingerprint=hashlib.sha256(text.encode()).hexdigest(),**extra)

@pytest.mark.parametrize('text,facts',[
    ('仅限2027届本科生报名。仅限2026届本科生报名。',{'graduation_year':2027,'education':'本科'}),
    ('英语四级成绩不低于425分加5分。',{'cet4_score':400}),
])
def test_ambiguous_or_bonus_conditions_do_not_become_definite_exclusion(text,facts):
    assert evaluate(doc(text),facts,as_of='2026-11-30')['status']=='unknown'

def test_unreviewed_ocr_is_never_an_eligibility_authority():
    source=doc('合成通知。仅限2027届本科生报名。',parts=[{'source_id':'body','text':'合成通知。'},{'source_id':'poster','kind':'image','text':'仅限2027届本科生报名。'}])
    result=evaluate(source,{'graduation_year':2026,'education':'本科'},as_of='2026-11-30')
    assert result['status']=='unknown'
    assert all(c['evidence']['excerpt'] in '合成通知。' for c in result['checks'])

def test_confirmation_rechecks_changed_deadline_status(tmp_path):
    s,a,_,docs=setup_actions(tmp_path)
    docs['reference:a']['text']='报名截止2026年12月1日。'
    d=s.propose(a,payload());assert d['checks'][0]['status']=='pass'
    s.clock=lambda:'2026-12-01T11:00:00+08:00'
    with pytest.raises(ActionError) as error:s.confirm(a,d['id'],d['revision'])
    assert error.value.code=='draft_conditions_changed'
    assert not s.projects(a)

def test_profile_revocation_during_source_read_prevents_confirmation(public_data,tmp_path):
    from app.main import create_app
    from conftest import SCHEMA_PATH
    from test_personal_matching import profile
    import json
    public_data.add()
    app=create_app(catalog_path=public_data.catalog_path,data_root=public_data.data_root,schema_path=SCHEMA_PATH,
        accounts_db_path=tmp_path/'a.sqlite3',auth_origin='http://127.0.0.1:3104')
    accounts=app.state.account_service;owner=accounts.register('reviewer','abcdef',accounts.issue_invite())['id']
    personal=app.state.account_personal_service.for_user(owner);snapshot=personal.save(profile(goals='学习'))
    assistant=app.state.assistant_service;chat=assistant.create(owner,['reference:synthetic_001']);chat=assistant.update(owner,chat['id'],{'use_profile':True})
    turn=assistant.send(owner,chat['id'],'a'*32,'准备计划',expected_revision=chat['revision'])
    with accounts.connect() as db:db.execute("UPDATE assistant_turns SET status='running' WHERE id=?",(turn['id'],))
    context=dict(conversation_id=chat['id'],revision=chat['revision'],use_profile=True,profile_version=snapshot['version'],turn_id=turn['id'])
    actions=app.state.action_service
    d=actions.propose(owner,dict(title='Plan',notice_ids=chat['notice_ids'],tasks=[{'title':'Read','notes':'','due_date':None}]),context=context)
    with accounts.connect() as db:db.execute("UPDATE assistant_turns SET status='finished',answer=? WHERE id=?",(json.dumps({'paragraphs':[],'pending_action_id':d['id']}),turn['id']))
    original=actions.resolve
    def revoke(key):
        value=original(key);personal.delete();return value
    actions.resolve=revoke
    with pytest.raises(ActionError):actions.confirm(owner,d['id'],d['revision'])
    assert not actions.projects(owner)
