"""Pure initial estimates use synthetic text and never open a personal database."""
import copy

import pytest

from app.personal.initial_rating import basic_rating, public_features
from app.personal.scoring import pending_rating


def document(title='公开通知', text=''):
    return dict(title=title, text=text)


def dimensions(rating):
    return {dimension['id']: dimension for dimension in rating['dimensions']}


@pytest.mark.parametrize('profile,doc,want', [
    ({}, document(), [2, 2, 2, 1, 2, 2]),
    (None, document('未知类型'), [2, 2, 2, 1, 2, 2]),
    ({}, document('编程工作坊'), [3, 4, 3, 1, 3, 3]),
    ({}, document('数学建模竞赛'), [3, 4, 4, 3, 2, 3]),
    ({}, document('一次讲座'), [3, 3, 2, 1, 4, 3]),
])
def test_every_article_has_six_explicit_estimates(profile, doc, want):
    rating = basic_rating(profile, doc)
    assert [d['score'] for d in rating['dimensions']] == want
    assert all(d['basis'] == 'estimate' and any(word in d['reason'] for word in ('初评', '预估', '类型基准'))
               for d in rating['dimensions'])
    assert rating['version'] == 'direction-score-v1'
    assert rating['method'] == 'estimate' and rating['status'] == 'partial'
    assert rating['total'] is None and rating['coverage'] == 100
    assert rating['evaluated_at'] is None
    assert rating['eligibility']['status'] == 'unknown'
    assert rating['advancement']['status'] == 'not_applicable'


def test_title_type_wins_over_a_different_body_type():
    rating = basic_rating({}, document('音乐分享会', '参加编程工作坊'))
    assert [d['score'] for d in rating['dimensions']] == [3, 3, 2, 1, 4, 3]


@pytest.mark.parametrize('profile,title,goal,interest', [
    ({'goals': '学习Python', 'interests': '人工智能'}, 'Python与机器学习', 4, 4),
    ({'ideas': '程序设计', 'focus': '拍照'}, '软件开发与摄影', 4, 4),
    ({'needs': '希望研究助理'}, '科研机会', 4, 2),
    ({'goals': 'Python', 'interests': '篮球'}, '音乐讲座', 2, 2),
    ({'goals': '不喜欢Python', 'interests': '篮球不感兴趣'}, 'Python篮球活动', 2, 2),
    ({'goals': 'AI', 'interests': '摄影'}, 'TRAIN与不提供摄影', 2, 2),
])
def test_personal_hits_use_positive_concepts_only(profile, title, goal, interest):
    scores = dimensions(basic_rating(profile, document(title)))
    assert scores['goal']['score'] == goal
    assert scores['interest']['score'] == interest


@pytest.mark.parametrize('body,growth,output,efficiency', [
    ('动手练习并获得导师反馈，提交作品，一小时', 4, 4, 4),
    ('不提供导师反馈，不安排练习，不要求提交作品', 2, 2, 2),
    ('需要连续三个月全职完成项目，一小时分享', 2, 4, 2),
    ('不需要长期驻点，一小时', 2, 2, 4),
    ('不含导师反馈，并非一小时', 2, 2, 2),
])
def test_features_are_estimates_and_do_not_assert_negated_benefits(body, growth, output, efficiency):
    scores = dimensions(basic_rating({}, document(text=body)))
    assert [scores[key]['score'] for key in ('growth', 'output', 'efficiency')] == [growth, output, efficiency]
    for dim in scores.values():
        for proof in dim['evidence']:
            assert proof['excerpt'] in body
            assert proof['location'] == 'body'


def test_only_first_6000_body_characters_can_influence_estimates():
    result = basic_rating({'goals': 'Python'}, document(text='甲' * 6000 + 'Python工作坊提交作品'))
    assert [d['score'] for d in result['dimensions']] == [2, 2, 2, 1, 2, 2]


def test_public_feature_cache_shares_content_without_sharing_personal_results():
    public_features.cache_clear()
    doc = document('Python工作坊')
    first = basic_rating({'goals': 'Python'}, doc)
    second = basic_rating({'goals': '篮球'}, doc)
    assert dimensions(first)['goal']['score'] == 4
    assert dimensions(second)['goal']['score'] == 2
    assert public_features.cache_info().hits == 1
    first['dimensions'][1]['evidence'].clear()
    assert dimensions(basic_rating({}, doc))['growth']['evidence']
    assert public_features.cache_info().maxsize == 2048


def test_partial_ai_preserves_valid_evidence_and_fills_missing_judgments():
    doc = document('Python工作坊', '提交作品')
    ai = pending_rating('partial', '保留已有警告')
    ai['dimensions'][0].update(score=5, reason='已有判断', evidence=[dict(location='title', excerpt='Python')])
    ai['dimensions'][1].update(score=0, reason='旧版最低分', evidence=[dict(location='body', excerpt='提交作品')])
    ai['dimensions'][2].update(score=5, reason='假引用', evidence=[dict(location='body', excerpt='原文没有这句话')])
    ai['dimensions'][3].update(score=5, basis='estimate', reason='本地预估', evidence=[dict(location='title', excerpt='Python')])
    ai['dimensions'][4].update(score=True, evidence=[dict(location='title', excerpt='Python')])
    ai['eligibility'].update(status='ineligible', reason='保留资格结论')
    ai['advancement'].update(status='pending', reason='保留官方政策待核验')
    ai['evaluated_at'] = '2026-11-01T00:00:00+00:00'
    original = copy.deepcopy(ai)
    result = basic_rating({'goals': 'Python'}, doc, ai)
    assert [d['score'] for d in result['dimensions']] == [5, 1, 4, 1, 3, 3]
    assert [d['basis'] for d in result['dimensions']] == ['evidence', 'evidence', 'estimate', 'estimate', 'estimate', 'estimate']
    assert result['method'] == 'hybrid' and result['total'] is None
    assert result['eligibility'] == original['eligibility']
    assert result['advancement'] == original['advancement']
    assert '保留已有警告' in result['warnings']
    assert result['evaluated_at'] == original['evaluated_at']
    result['eligibility']['evidence'].append({'location': 'title', 'excerpt': 'Python'})
    assert ai == original


@pytest.mark.parametrize('status', ['pending', 'budget', 'unavailable', 'failed'])
def test_empty_ai_keeps_lifecycle_separate_from_available_estimates(status):
    result = basic_rating({}, document(), pending_rating(status, '现有生命周期原因'))
    assert result['status'] == 'partial' and result['ai_status'] == status
    assert result['method'] == 'estimate' and result['coverage'] == 100
    assert '现有生命周期原因' in result['warnings']


def test_full_valid_ai_is_preserved_as_ai_and_reweighted():
    ai = pending_rating('complete')
    ai['eligibility']['status'] = 'eligible'
    for dim in ai['dimensions']:
        dim.update(score=4, reason='已有判断', evidence=[dict(location='title', excerpt='Python')])
    result = basic_rating({}, document('Python'), ai)
    assert result['method'] == 'ai' and result['status'] == 'complete'
    assert result['total'] == 80 and result['coverage'] == 100
    assert all(d['basis'] == 'evidence' for d in result['dimensions'])


@pytest.mark.parametrize('profile,status', [({'goals': '保研'}, 'pending'), ({'goals': '不考虑保研'}, 'not_applicable')])
def test_local_estimate_does_not_manufacture_advancement_policy(profile, status):
    advancement = basic_rating(profile, document('竞赛'))['advancement']
    assert advancement['status'] == status
    assert advancement['source_url'] is None and advancement['policy_id'] is None


@pytest.mark.parametrize('status', [None, True, 5, [], {}, 'invented'])
def test_invalid_ai_lifecycle_is_not_exposed(status):
    ai = pending_rating()
    ai['status'] = status
    result = basic_rating({}, document(), ai)
    assert 'ai_status' not in result


def test_local_estimate_cannot_invent_ai_lifecycle_or_timestamp_on_reuse():
    local = basic_rating({}, document())
    local['evaluated_at'] = 'a-local-timestamp-is-not-an-ai-evaluation'
    result = basic_rating({}, document(), local)
    assert 'ai_status' not in result
    assert result['evaluated_at'] is None


@pytest.mark.parametrize('body', [
    '导师反馈不提供，提交作品不要求。',
    '导师反馈不安排，提交作品未要求。',
    '导师反馈未提供，提交作品均不要求。',
    '导师反馈：不提供，提交作品（不要求）。',
    '导师反馈 都不安排，提交作品: 未要求。',
])
def test_postposed_explicit_negation_cannot_raise_estimated_benefits(body):
    scores = dimensions(basic_rating({}, document(text=body)))
    assert scores['growth']['score'] == 2
    assert scores['output']['score'] == 2


@pytest.mark.parametrize('body', [
    '提供导师反馈。下一环节不安排。提交作品。其他环节不要求。',
    '导师反馈\n不安排其他环节。提交作品\n不要求其他材料。',
])
def test_postposed_negation_does_not_cross_sentences_or_newlines(body):
    scores = dimensions(basic_rating({}, document(text=body)))
    assert scores['growth']['score'] == 4
    assert scores['output']['score'] == 4
