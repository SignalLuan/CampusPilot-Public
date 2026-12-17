"""Free initial scoring does not replace paid work or cross owner boundaries."""
import json

from app.personal.service import PersonalService
from app.model_budget import ModelBudget
from test_direction_service import FakeScorer,article,profile
from test_personal_matching import profile as legacy_profile


def test_every_followed_document_has_six_initial_scores_without_ai_consent(tmp_path):
    scorer=FakeScorer()
    docs=[article(),{**article('collected:b'),'title':'篮球活动','text':'篮球兴趣交流'}]
    service=PersonalService(tmp_path/'personal.sqlite3',lambda:docs,scorer=scorer)
    result=service.save(legacy_profile(goals='Python'))
    assert len(result['matches'])==2
    assert {m['status'] for m in result['matches']}=={'related','undetermined'}
    for match in result['matches']:
        rating=match['rating']
        assert rating['method']=='estimate' and rating['status']=='partial'
        assert rating['ai_status']=='unavailable'
        assert all(1<=d['score']<=5 and d['basis']=='estimate' for d in rating['dimensions'])
    assert service.evaluate_pending()==0 and not scorer.calls
    with service.connect(readonly=True) as db:assert db.execute('SELECT count(*) FROM direction_ratings').fetchone()[0]==0


def test_initial_scores_do_not_block_ai_queue_or_pollute_ai_cache(tmp_path):
    scorer=FakeScorer();service=PersonalService(tmp_path/'personal.sqlite3',lambda:[article()],scorer=scorer)
    service.save(profile(goals='Python'))
    assert service.get()['matches'][0]['rating']['method']=='estimate'
    assert service.evaluate_pending()==1
    result=service.get()['matches'][0]['rating']
    assert result['method']=='hybrid'
    assert result['dimensions'][0]['score']==5 and result['dimensions'][0]['basis']=='evidence'
    assert all(d['basis']=='estimate' for d in result['dimensions'][1:])
    with service.connect(readonly=True) as db:
        cached=json.loads(db.execute('SELECT data FROM direction_ratings').fetchone()[0])
        assert cached['method']=='ai' and sum(d['score'] is None for d in cached['dimensions'])==5
    service.scan();service.evaluate_pending()
    assert len(scorer.calls)==1


def test_no_model_and_excluded_article_still_have_local_estimates(tmp_path):
    service=PersonalService(tmp_path/'personal.sqlite3',lambda:[article()])
    result=service.save(legacy_profile(avoid='Python'))
    match=result['matches'][0]
    assert match['status']=='excluded' and match['rating']['method']=='estimate'
    assert all(d['basis']=='estimate' for d in match['rating']['dimensions'])
    assert service.evaluate_pending()==0


def test_exhausted_budget_keeps_full_initial_scores_without_model_call(tmp_path):
    scorer=FakeScorer();scorer.budget=ModelBudget(tmp_path/'budget.sqlite3',limit=0)
    service=PersonalService(tmp_path/'personal.sqlite3',lambda:[article()],scorer=scorer)
    result=service.save(profile(goals='Python'))['matches'][0]['rating']
    assert result['ai_status']=='budget' and result['method']=='estimate'
    assert all(d['score'] is not None for d in result['dimensions'])
    assert service.evaluate_pending()==0 and not scorer.calls
