from types import SimpleNamespace
import sqlite3
from app.personal.assessment_queue import AssessmentQueue
from test_direction_scoring import PROFILE

def test_candidates_use_local_priority_with_stable_ties_and_keep_unknown():
    queue=AssessmentQueue(None,None)
    docs=[{'key':'low','title':'校园资讯','text':'普通资讯','url':'https://example.edu/low','content_complete':True},
          {'key':'high','title':'Python编程实践与作品提交','text':'包含代码实践、反馈和作品提交。','url':'https://example.edu/high','content_complete':True}]
    profile={**PROFILE,'goals':'编程实践','interests':'编程','focus':'Python'}
    assert queue.prioritize(profile,docs)[0]['key']=='high'
    assert len(queue.prioritize(profile,docs))==2
    assert [d['key'] for d in queue.prioritize(profile,[docs[0],{**docs[0],'key':'aaa'}])]==['aaa','low']

def test_model_and_prompt_versions_invalidate_cache_but_weights_do_not():
    scorer=SimpleNamespace(generator=SimpleNamespace(_model='model-a'))
    queue=AssessmentQueue(None,scorer)
    doc={'key':'a','title':'编程实践','text':'实践','url':'https://example.edu/a','content_complete':True}
    first=queue.key(PROFILE,doc)
    scorer.generator._model='model-b'
    assert queue.key(PROFILE,doc)!=first
    second=queue.key(PROFILE,doc)
    other={**PROFILE,'evaluation':{**PROFILE.get('evaluation',{}),'priority':'growth'}}
    assert queue.key(other,doc)==second
