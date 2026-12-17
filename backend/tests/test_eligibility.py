import hashlib
import pytest
from app.eligibility.rules import evaluate

def document(text,complete=True):
    return dict(key='reference:a',title='合成报名通知',text=text,complete=complete,
                href='/opportunities/a',fingerprint=hashlib.sha256(text.encode()).hexdigest())

@pytest.mark.parametrize('text,facts,state',[
    ('仅限2027届本科生报名。',{'graduation_year':2027,'education':'本科'},'pass'),
    ('仅限2027届本科生报名。',{'graduation_year':2026,'education':'本科'},'fail'),
    ('仅限2027届本科生报名。',{},'unknown'),
    ('英语四级成绩不低于425分。',{'cet4_score':425},'pass'),
    ('英语四级成绩不低于425分。',{'cet4_score':424},'fail'),
    ('英语四级成绩不低于425分或雅思6分。',{'cet4_score':400},'unknown'),
    ('报名截止2026年12月3日。',{},'pass'),
    ('报名截止2026年6月3日。',{},'fail'),
    ('报名截止12月3日。',{},'unknown'),
    ('不要求英语四级成绩。',{'cet4_score':0},'unknown'),
    ('需学院审核同意后报名。',{},'unknown'),
    ('仅限2027届本科生且年龄不超过22岁报名。',{'graduation_year':2027,'education':'本科'},'unknown'),
    ('英语四级成绩不低于425分且必须有省级奖项。',{'cet4_score':500},'unknown'),
    ('仅限2027届本科生且已修读线性代数课程报名。',{'graduation_year':2027,'education':'本科'},'unknown'),
    ('2026年11月20日发布报名通知，报名截止12月3日。',{},'unknown'),
])
def test_explicit_conditions_and_conservative_unknown(text,facts,state):
    result=evaluate(document(text),facts,as_of='2026-11-30')
    assert result['status']==state
    for row in result['checks']:
        assert row['evidence']['excerpt'] in text
        assert row['evidence']['fingerprint']==document(text)['fingerprint']

def test_partial_reading_never_proves_all_conditions_met():
    result=evaluate(document('仅限2027届本科生报名。',False),{'graduation_year':2027,'education':'本科'},as_of='2026-11-30')
    assert result['status']=='unknown'
    assert any('范围' in reason for reason in result['warnings'])

def test_facts_are_strict_and_do_not_accept_booleans_or_arbitrary_fields():
    for facts in ({'cet4_score':True},{'owner_id':'someone'},{'rank_percent':101}):
        with pytest.raises(ValueError):evaluate(document('英语四级成绩不低于425分。'),facts,as_of='2026-11-30')
