"""Per-owner assessment cache and background flow, synthetic model only."""
import json

import pytest

from app.personal.service import PersonalService
from test_personal_matching import profile as base_profile


def profile(**fields):
    result=base_profile(**fields)
    result['evaluation']={'ai_consent':True,**result.get('evaluation',{})}
    return result


def article(key='collected:a',text='Python项目实践，有导师反馈，每周参与两小时。'):
    return dict(key=key,title='Python工作坊',text=text,url='https://example.sysu.edu.cn/a',href='/updates/'+'a'*32,content_complete=True)


class FakeScorer:
    configured=True
    def __init__(self):self.calls=[];self.hook=None
    def evaluate_batch(self,who,docs,request_id):
        from app.personal.scoring import pending_rating
        self.calls.append((who,docs,request_id))
        if self.hook:self.hook()
        ratings={}
        for doc in docs:
            rating=pending_rating('partial','测试评分')
            rating['dimensions'][0].update(score=5,reason='对应目标',evidence=[{'location':'body','excerpt':doc['text']}])
            ratings[doc['key']]=rating
        return ratings


def make(tmp_path,docs=None,scorer=None):
    docs=docs if docs is not None else [article()]
    scorer=scorer or FakeScorer()
    return PersonalService(tmp_path/'personal.sqlite3',lambda:docs,scorer=scorer),scorer


def test_save_and_get_never_call_model_then_background_caches(tmp_path):
    service,scorer=make(tmp_path)
    first=service.save(profile(goals='学习Python'))
    assert not scorer.calls
    assert first['matches'][0]['rating']['status']=='partial'
    assert first['matches'][0]['rating']['ai_status']=='pending'
    assert first['matches'][0]['rating']['method']=='estimate'
    service.get();service.scan()
    assert not scorer.calls
    assert service.evaluate_pending()==1
    result=service.get()['matches'][0]['rating']
    assert result['status']=='partial' and result['dimensions'][0]['score']==5
    service.scan();service.evaluate_pending();service.get()
    assert len(scorer.calls)==1


def test_weight_changes_reuse_score_but_changed_goal_reassesses(tmp_path):
    service,scorer=make(tmp_path)
    service.save(profile(goals='学习Python'));service.evaluate_pending()
    changed=profile(goals='学习Python',evaluation={'priority':'growth'})
    snapshot=service.save(changed)
    assert snapshot['profile']['evaluation']['priority']=='growth'
    assert snapshot['matches'][0]['rating']['coverage']==100
    assert sum(d['basis']=='evidence' for d in snapshot['matches'][0]['rating']['dimensions'])==1
    service.evaluate_pending()
    assert len(scorer.calls)==1
    service.save(profile(goals='用Python做科研'));service.evaluate_pending()
    assert len(scorer.calls)==2


def test_same_article_aliases_are_evaluated_once_per_owner(tmp_path):
    docs=[article(),{**article(),'key':'reference:alias','href':'/opportunities/alias'}]
    a,scorer=make(tmp_path/'a',docs)
    b,_=make(tmp_path/'b',docs,scorer)
    for service in (a,b):
        service.save(profile(interests='Python'));service.evaluate_pending()
        assert all(m['rating']['dimensions'][0]['score']==5 for m in service.get()['matches'])
    assert len(scorer.calls)==2 and all(len(call[1])==1 for call in scorer.calls)
    assert scorer.calls[0][2]!=scorer.calls[1][2]


def test_old_response_cannot_overwrite_changed_profile_or_deleted_profile(tmp_path):
    service,scorer=make(tmp_path)
    service.save(profile(goals='学习Python'))
    scorer.hook=lambda:service.save(profile(interests='摄影'))
    service.evaluate_pending()
    snapshot=service.get()
    assert snapshot['profile']['interests']=='摄影'
    assert snapshot['matches'][0]['status']=='undetermined'
    assert snapshot['matches'][0]['rating']['method']=='estimate'
    assert all(d['basis']=='estimate' for d in snapshot['matches'][0]['rating']['dimensions'])
    scorer.hook=None
    service.save(profile(goals='Python实践'))
    scorer.hook=service.delete
    service.evaluate_pending()
    assert service.get()['profile'] is None
    with service.connect(readonly=True) as db:
        assert db.execute('SELECT count(*) FROM direction_ratings').fetchone()[0]==0


def test_unfollowed_document_is_not_revived_by_returning_evaluation(tmp_path):
    docs=[article()];service,scorer=make(tmp_path,docs)
    service.save(profile(goals='Python'))
    def unfollow():
        docs.clear();service.invalidate_matches();service.scan()
    scorer.hook=unfollow
    service.evaluate_pending()
    assert service.get()['matches']==[]


def test_request_is_bounded_and_failure_is_not_retried(tmp_path):
    docs=[{**article(),'key':'collected:'+str(i),'url':'https://example.sysu.edu.cn/'+str(i)} for i in range(6)]
    service,scorer=make(tmp_path,docs)
    service.save(profile(goals='Python'))
    assert service.evaluate_pending()==4
    assert service.evaluate_pending()==2
    assert service.evaluate_pending()==0
    assert all(len(call[1])<=4 for call in scorer.calls)
    with service.connect() as db:
        db.execute('DELETE FROM direction_ratings')
    def broken():raise RuntimeError('private upstream diagnostic')
    scorer.hook=broken
    service.evaluate_pending();service.evaluate_pending()
    calls=len(scorer.calls)
    service.evaluate_pending()
    assert len(scorer.calls)==calls
    assert 'private upstream diagnostic' not in json.dumps(service.get())


def test_optional_settings_validation_and_unavailable_scorer(tmp_path):
    scorer=FakeScorer();scorer.configured=False
    service,_=make(tmp_path,scorer=scorer)
    saved=service.save(profile(interests='Python',evaluation={'college':'合成学院','graduation_year':'2029','weekly_hours':'4'}))
    assert saved['profile']['evaluation']['college']=='合成学院'
    assert saved['matches'][0]['rating']['method']=='estimate'
    assert saved['matches'][0]['rating']['ai_status']=='unavailable'
    assert service.evaluate_pending()==0 and not scorer.calls
    for evaluation in ({'unknown':1},{'priority':'fake'},{'weights':{'goal':100}},{'school':'x'*2001}):
        with pytest.raises(ValueError):service.save(profile(evaluation=evaluation))


def test_deleted_then_recreated_profile_allocates_new_durable_attempt(tmp_path):
    from app.model_budget import ModelBudget
    class BudgetScorer(FakeScorer):
        def __init__(self):super().__init__();self.budget=ModelBudget(tmp_path/'budget.sqlite3')
        def evaluate_batch(self,who,docs,request_id):
            with self.budget.request(request_id):return super().evaluate_batch(who,docs,request_id)
    scorer=BudgetScorer();service,_=make(tmp_path,scorer=scorer)
    for who in (profile(goals='Python'),profile(goals='用Python做统计'),profile(goals='Python')):
        service.save(who);service.evaluate_pending()
        assert service.get()['matches'][0]['rating']['dimensions'][0]['score']==5
    service.delete();service.save(profile(goals='Python'));service.evaluate_pending()
    assert service.get()['matches'][0]['rating']['dimensions'][0]['score']==5
    assert scorer.budget.stats()['used']==4
    with service.connect(readonly=True) as db:
        assert db.execute('SELECT attempt_id FROM direction_ratings').fetchone()[0]


def test_policy_revision_reassesses_and_removed_sources_drop_cached_evidence(tmp_path):
    class Policies:
        value='revision-1'
        def revision(self):return self.value
    docs=[article()];scorer=FakeScorer();scorer.policies=Policies()
    service,_=make(tmp_path,docs,scorer)
    service.save(profile(goals='Python'));service.evaluate_pending()
    scorer.policies.value='revision-2'
    service.scan();service.evaluate_pending()
    assert len(scorer.calls)==2
    docs.clear();service.scan()
    with service.connect(readonly=True) as db:
        assert db.execute('SELECT count(*) FROM direction_ratings').fetchone()[0]==0


def test_paid_background_never_starts_before_unique_owner_acquired(public_data,tmp_path):
    import asyncio
    from app.main import create_app
    from conftest import SCHEMA_PATH
    public_data.add()
    app=create_app(catalog_path=public_data.catalog_path,data_root=public_data.data_root,schema_path=SCHEMA_PATH,
                   accounts_db_path=tmp_path/'accounts.sqlite3',auth_origin='http://127.0.0.1:3104')
    started=[]
    app.state.account_personal_service.start=lambda:started.append('paid')
    def refused():raise ValueError('worker_already_running')
    app.state.report_coordinator.start=refused
    async def run():
        with pytest.raises(ValueError):
            async with app.router.lifespan_context(app):pass
    asyncio.run(run())
    assert started==[]


def test_legacy_profile_does_not_opt_in_to_external_model(tmp_path):
    service,scorer=make(tmp_path)
    result=service.save(base_profile(goals='Python'))
    assert result['matches'][0]['rating']['method']=='estimate'
    assert result['matches'][0]['rating']['ai_status']=='unavailable'
    assert service.evaluate_pending()==0 and not scorer.calls
