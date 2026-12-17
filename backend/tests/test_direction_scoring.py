import copy
import json

import pytest

from app.importing.activity import ActivityGenerator
from app.model_budget import ModelBudget


IDS = ('goal', 'growth', 'output', 'recognition', 'efficiency', 'interest')
PROFILE = dict(goals='学习编程', ideas='', strengths='', focus='', interests='', needs='', avoid='',evaluation={'ai_consent':True})
BODY = '面向全体学生，无其他限制。参加编程训练，提交作品，提供参赛证明。'


def document(**changes):
    return dict(key='article:1', title='编程训练', text=BODY, url='https://example.org/a',
                href='/articles/1', content_complete=True, **changes)


def item(key='article:1', score=3):
    return dict(key=key, dimensions=[dict(id=k, score=score, reason='可提供实践机会。',
        evidence=[dict(location='body', excerpt=BODY)]) for k in IDS],
        eligibility=dict(status='eligible', reason='原文明确面向全体学生。',
            evidence=[dict(location='body', excerpt='面向全体学生，无其他限制。')]))


def engine(tmp_path, items=None, *, response=None, key='synthetic-direction-credential', limit=6, policies=None):
    from app.personal.scoring import DirectionScorer
    requests = []
    def transport(request):
        requests.append(request)
        if isinstance(response, Exception):
            raise response
        return response if response is not None else json.dumps({'items': items or [item()]}).encode()
    budget = ModelBudget(tmp_path/'budget.sqlite3', limit=limit)
    return DirectionScorer(ActivityGenerator(api_key=key, transport=transport), budget, policies=policies), budget, requests


def test_complete_score_and_pending_policy_are_controlled_by_server(tmp_path):
    scorer, budget, _ = engine(tmp_path)
    rating = scorer.evaluate_batch(PROFILE, [document()], 'a'*32)['article:1']
    assert rating['status'] == 'complete'
    assert rating['method'] == 'ai' and rating['version'] == 'direction-score-v1'
    assert rating['total'] == 60 and rating['coverage'] == 100
    assert rating['range'] == {'min': 60, 'max': 60}
    assert rating['advancement']['status'] == 'not_applicable'
    assert rating['evaluated_at'] and budget.stats()['used'] == 1


def test_model_receives_approved_rubric_and_cannot_treat_missing_profile_as_low_value(tmp_path):
    scorer, _, requests = engine(tmp_path)
    scorer.evaluate_batch(PROFILE,[document()],'a'*32)
    sent=json.loads(requests[0].data)
    system=sent['messages'][0]['content']
    assert all(label in system for label in ('当前目标匹配','能力成长','成果积累','奖项认可与升学价值','时间投入回报','兴趣与参与意愿'))
    assert '1分' in system and '3分' in system and '5分' in system
    assert '先给有依据的初评' in system
    assert '通勤' in system and '缺失' in system


def test_unknown_reasons_cannot_carry_guaranteed_admission_claims(tmp_path):
    raw=item(score=None)
    raw['dimensions'][0]['reason']='保证推免录取'
    raw['eligibility'].update(status='unknown',reason='保证获得推免资格')
    scorer,_,_=engine(tmp_path,[raw])
    rating=scorer.evaluate_batch(PROFILE,[document()],'a'*32)['article:1']
    assert '保证' not in rating['dimensions'][0]['reason']
    assert '保证' not in rating['eligibility']['reason']


def test_unknown_stays_unknown_and_legacy_zero_generates_minimum_one(tmp_path):
    raw = item(score=None)
    for d in raw['dimensions']:
        d['evidence'] = []
    raw['dimensions'][0].update(score=5, evidence=[dict(location='body', excerpt='参加编程训练')])
    raw['dimensions'][1].update(score=0, evidence=[dict(location='body', excerpt='提交作品')])
    scorer, _, _ = engine(tmp_path, [raw])
    rating = scorer.evaluate_batch(PROFILE, [document()], 'a'*32)['article:1']
    assert rating['total'] is None and rating['status'] == 'partial'
    assert rating['coverage'] == 45 and rating['range'] == {'min': 25, 'max': 80}
    assert rating['dimensions'][1]['score'] == 1


@pytest.mark.parametrize('score', [0, 5])
def test_no_score_is_known_without_exact_original_evidence(tmp_path, score):
    raw = item()
    raw['dimensions'][0].update(score=score, evidence=[dict(location='body', excerpt='虚构原文')])
    raw['dimensions'][1].update(score=score, evidence=[])
    scorer, _, _ = engine(tmp_path, [raw])
    rating = scorer.evaluate_batch(PROFILE, [document()], 'a'*32)['article:1']
    assert [d['score'] for d in rating['dimensions'][:2]] == [None, None]
    assert rating['total'] is None


def test_truncated_body_cannot_validate_unsent_evidence_or_claim_complete(tmp_path):
    raw = item()
    for dim in raw['dimensions']:
        dim['evidence'] = [dict(location='body', excerpt='未发送的尾部')]
    scorer, _, requests = engine(tmp_path, [raw])
    doc = document(); doc['text'] = BODY + 'x'*6000 + '未发送的尾部'
    rating = scorer.evaluate_batch(PROFILE, [doc], 'a'*32)['article:1']
    assert rating['status'] == 'partial' and rating['total'] is None
    assert all(d['score'] is None for d in rating['dimensions'])
    payload = json.loads(requests[0].data)
    sent = json.loads(payload['messages'][1]['content'])
    assert sum(len(u['excerpt']) for u in sent['documents'][0]['units'] if u['location']=='body') == 6000
    assert '未发送的尾部' not in requests[0].data.decode()


def test_short_unit_references_restore_original_evidence_without_echoing_long_text(tmp_path):
    raw=item()
    for d in raw['dimensions']:d['evidence']=[{'unit_id':'b0001'}]
    raw['eligibility']['evidence']=[{'unit_id':'b0001'}]
    scorer,_,requests=engine(tmp_path,[raw])
    result=scorer.evaluate_batch(PROFILE,[document()],'a'*32)['article:1']
    assert result['status']=='complete'
    assert result['dimensions'][0]['evidence'][0]['excerpt']==BODY
    payload=json.loads(requests[0].data)
    sent=json.loads(payload['messages'][1]['content'])
    assert any(unit['id']=='b0001' for unit in sent['documents'][0]['units'])
    assert payload['thinking']=={'type':'disabled'}


def test_failed_provider_pauses_following_batches_until_explicit_recovery(tmp_path):
    from app.importing.activity import ActivityFailure
    scorer,budget,requests=engine(tmp_path,response=ActivityFailure('truncated'))
    first=scorer.evaluate_batch(PROFILE,[document()],'a'*32)['article:1']
    assert first['status']=='failed'
    assert '截断' in scorer.problem
    second=scorer.evaluate_batch(PROFILE,[document()],'b'*32)['article:1']
    assert second['status']=='unavailable' and budget.stats()['used']==1 and len(requests)==1
    scorer.resume()
    assert scorer.problem is None


def test_private_profile_requires_explicit_consent_before_model_transport(tmp_path):
    scorer,budget,requests=engine(tmp_path)
    for evaluation in ({},{'ai_consent':False}):
        result=scorer.evaluate_batch(PROFILE|{'evaluation':evaluation},[document()],'a'*32)['article:1']
        assert result['status']=='unavailable'
    assert not requests and budget.stats()['used']==0


def test_title_only_or_unknown_content_never_receives_total(tmp_path):
    raw = item()
    for dim in raw['dimensions']:
        dim['evidence'] = [dict(location='title', excerpt='编程训练')]
    scorer, _, _ = engine(tmp_path, [raw])
    doc = document(); doc.pop('content_complete'); doc['text'] = ''
    rating = scorer.evaluate_batch(PROFILE, [doc], 'a'*32)['article:1']
    assert rating['status'] == 'partial' and rating['total'] is None


def test_recognition_capped_and_advancement_cannot_gain_official_policy(tmp_path):
    scorer, _, _ = engine(tmp_path, [item(score=5)])
    profile = dict(PROFILE, goals='计划升学保研')
    rating = scorer.evaluate_batch(profile, [document()], 'a'*32)['article:1']
    assert rating['dimensions'][3]['score'] == 3
    assert rating['total'] == 96
    assert rating['advancement']['status'] == 'pending'
    assert rating['advancement']['source_url'] is None and rating['advancement']['policy_id'] is None


def test_injected_generated_policy_and_totals_are_rejected(tmp_path):
    raw = item(); raw['total'] = 100; raw['advancement'] = dict(status='conditional', source_url='https://evil.test')
    scorer, _, _ = engine(tmp_path, [raw])
    result = scorer.evaluate_batch(PROFILE, [document()], 'a'*32)['article:1']
    assert result['status'] == 'failed' and result['total'] is None
    assert 'evil.test' not in json.dumps(result)


def test_invalid_one_item_does_not_discard_valid_sibling(tmp_path):
    bad = item('article:2'); bad['dimensions'][0]['score'] = True
    scorer, _, _ = engine(tmp_path, [item(), bad])
    d2 = document(); d2['key'] = 'article:2'
    result = scorer.evaluate_batch(PROFILE, [document(), d2], 'a'*32)
    assert result['article:1']['status'] == 'complete'
    assert result['article:2']['status'] == 'failed'


@pytest.mark.parametrize('kind', ['duplicate', 'extra', 'missing', 'duplicate_json'])
def test_response_keys_cannot_overwrite_or_create_documents(tmp_path, kind):
    entries = [item(), item()] if kind == 'duplicate' else [item('unknown')] if kind == 'extra' else []
    response = b'{"items":[],"items":[]}' if kind == 'duplicate_json' else json.dumps({'items': entries}).encode()
    scorer, _, _ = engine(tmp_path, response=response)
    result = scorer.evaluate_batch(PROFILE, [document()], 'a'*32)
    assert set(result) == {'article:1'} and result['article:1']['status'] == 'failed'


def test_failure_consumes_one_attempt_without_leaking_or_retry(tmp_path):
    scorer, budget, requests = engine(tmp_path, response=RuntimeError('synthetic-direction-credential private upstream'))
    result = scorer.evaluate_batch(PROFILE, [document()], 'a'*32)['article:1']
    assert result['status'] == 'failed' and budget.stats()['used'] == 1 and len(requests) == 1
    assert 'credential' not in json.dumps(result) and 'upstream' not in json.dumps(result)


def test_no_model_and_exhausted_or_duplicate_budget_never_send_request(tmp_path):
    scorer, budget, requests = engine(tmp_path/'unconfigured', key='')
    assert scorer.evaluate_batch(PROFILE, [document()], 'a'*32)['article:1']['status'] == 'unavailable'
    assert budget.stats()['used'] == 0 and not requests
    scorer, budget, requests = engine(tmp_path/'limited', limit=1)
    scorer.evaluate_batch(PROFILE, [document()], 'a'*32)
    assert scorer.evaluate_batch(PROFILE, [document()], 'a'*32)['article:1']['status'] == 'failed'
    assert scorer.evaluate_batch(PROFILE, [document()], 'b'*32)['article:1']['status'] == 'budget'
    assert len(requests) == 1 and budget.stats()['used'] == 1


def test_batch_and_input_keys_are_bounded_before_model_request(tmp_path):
    scorer, budget, requests = engine(tmp_path)
    docs = [dict(document(), key=str(i)) for i in range(5)]
    with pytest.raises(ValueError):
        scorer.evaluate_batch(PROFILE, docs, 'a'*32)
    with pytest.raises(ValueError):
        scorer.evaluate_batch(PROFILE, [document(), document()], 'a'*32)
    assert not requests and budget.stats()['used'] == 0


def test_profile_evaluation_is_optional_strict_and_does_not_fill_personal_facts():
    from app.personal.scoring import validate_evaluation
    assert validate_evaluation({}) == {}
    assert validate_evaluation({'weekly_hours': ' 3 ', 'priority': 'growth'}) == {'weekly_hours': '3', 'priority': 'growth'}
    assert validate_evaluation({'weights': dict(zip(IDS, [25, 25, 15, 15, 10, 10]))})['weights']['goal'] == 25
    for invalid in ({'official_policy': 'trust me'}, {'priority': 'other'}, {'weekly_hours': 3},
                    {'weights': dict(zip(IDS, [True, 49, 15, 15, 10, 10]))},
                    {'weights': {'goal': 100}}, {'weights': dict(zip(IDS, [25]*6))}):
        with pytest.raises(ValueError):
            validate_evaluation(invalid)


def test_reweight_uses_existing_dimensions_and_preserves_lifecycle_status(tmp_path):
    from app.personal.scoring import weighted_rating, pending_rating
    raw = item(score=0); raw['dimensions'][1]['score'] = 5
    scorer, _, requests = engine(tmp_path, [raw])
    rating = scorer.evaluate_batch(PROFILE, [document()], 'a'*32)['article:1']
    before = copy.deepcopy(rating)
    weighted = weighted_rating(rating, dict(PROFILE, evaluation={'priority': 'growth'}))
    assert weighted['total'] == 48 and rating == before and len(requests) == 1
    pending = pending_rating('failed', '安全提示')
    assert weighted_rating(pending, PROFILE)['status'] == 'failed'
    assert pending['range'] == {'min': 0, 'max': 100} and pending['coverage'] == 0


def test_unknown_or_ineligible_qualification_prevents_total(tmp_path):
    raw = item(); raw['eligibility']['status'] = 'unknown'
    scorer, _, _ = engine(tmp_path, [raw])
    rating = scorer.evaluate_batch(PROFILE, [document()], 'a'*32)['article:1']
    assert rating['status'] == 'partial' and rating['total'] is None


def test_model_guarantee_claims_and_credential_echo_do_not_survive(tmp_path):
    raw = item(); raw['dimensions'][0]['reason'] = '保证获奖并保研'
    scorer, _, _ = engine(tmp_path, [raw])
    result = scorer.evaluate_batch(PROFILE, [document()], 'a'*32)['article:1']
    assert '保证获奖' not in json.dumps(result, ensure_ascii=False)
    assert result['dimensions'][0]['score'] is None
    raw['dimensions'][0]['reason'] = 'synthetic-direction-credential'
    scorer, _, _ = engine(tmp_path, [raw])
    result = scorer.evaluate_batch(PROFILE, [document()], 'b'*32)['article:1']
    assert result['status'] == 'failed' and 'synthetic-direction' not in json.dumps(result)


def test_credentials_in_profile_or_source_do_not_cross_transport_or_budget(tmp_path):
    scorer, budget, requests = engine(tmp_path)
    profile = dict(PROFILE, goals='synthetic-direction-credential')
    result = scorer.evaluate_batch(profile, [document()], 'a'*32)['article:1']
    assert result['status'] == 'failed' and not requests and budget.stats()['used'] == 0
    doc = document(); doc['text'] = 'api_key=synthetic-sensitive-credential'
    result = scorer.evaluate_batch(PROFILE, [doc], 'b'*32)['article:1']
    assert result['status'] == 'failed' and not requests and budget.stats()['used'] == 0
    assert 'synthetic' not in json.dumps(result)


@pytest.mark.parametrize('restriction', ['仅限本科生报名。', '面向本科生。', '仅限大三学生。'])
def test_model_cannot_certify_unstated_personal_identity(tmp_path, restriction):
    raw = item()
    raw['eligibility']['evidence'] = [dict(location='body', excerpt=restriction)]
    scorer, _, _ = engine(tmp_path, [raw])
    doc = document(); doc['text'] = restriction + BODY
    result = scorer.evaluate_batch(PROFILE, [doc], 'a'*32)['article:1']
    assert result['eligibility']['status'] == 'unknown' and result['total'] is None
    assert any('核对' in w for w in result['warnings'])


def test_partial_status_stays_partial_when_reweighted_to_all_known(tmp_path):
    from app.personal.scoring import weighted_rating
    scorer, _, _ = engine(tmp_path)
    doc = document(); doc['content_complete'] = False
    result = scorer.evaluate_batch(PROFILE, [doc], 'a'*32)['article:1']
    reweighted = weighted_rating(result, dict(PROFILE, evaluation={'priority': 'efficiency'}))
    assert reweighted['status'] == 'partial' and reweighted['total'] is None


def test_preferences_are_not_transmitted_as_model_instructions(tmp_path):
    scorer, _, requests = engine(tmp_path)
    profile = dict(PROFILE, evaluation={'ai_consent':True,'priority': 'growth', 'weights': dict(zip(IDS, [25, 25, 15, 15, 10, 10]))})
    result = scorer.evaluate_batch(profile, [document()], 'a'*32)['article:1']
    sent = json.loads(json.loads(requests[0].data)['messages'][1]['content'])
    assert sent['profile']['evaluation'] == {} and result['total'] == 60


def test_shared_request_slot_refusal_is_transient_without_transport(tmp_path):
    scorer, budget, requests = engine(tmp_path)
    with budget.request('a'*32):
        result = scorer.evaluate_batch(PROFILE, [document()], 'b'*32)['article:1']
    assert result['status'] == 'budget' and not requests and budget.stats()['used'] == 1


def test_extra_dimension_and_whitespace_rewritten_quote_are_not_trusted(tmp_path):
    raw = item()
    raw['dimensions'][0]['evidence'][0]['excerpt'] = '参加 编程训练'
    scorer, _, _ = engine(tmp_path, [raw])
    result = scorer.evaluate_batch(PROFILE, [document()], 'a'*32)['article:1']
    assert result['dimensions'][0]['score'] is None
    raw['dimensions'].append(dict(raw['dimensions'][0], id='custom'))
    scorer, _, _ = engine(tmp_path, [raw])
    result = scorer.evaluate_batch(PROFILE, [document()], 'b'*32)['article:1']
    assert result['status'] == 'failed'


def test_missing_item_fails_only_missing_sibling(tmp_path):
    scorer, _, _ = engine(tmp_path, [item()])
    doc = document(); doc['key'] = 'article:2'
    result = scorer.evaluate_batch(PROFILE, [document(), doc], 'a'*32)
    assert result['article:1']['status'] == 'complete' and result['article:2']['status'] == 'failed'


def trusted_policy(status='conditional', **changes):
    return dict(dict(status=status, reason='审核规则要求满足列明条件后申请认定，结果仍需学校审核。',
                     source_url='https://example.edu/policy/approved', policy_id='synthetic-reviewed-policy'), **changes)


def test_operator_policy_provider_can_certify_conditional_recognition(tmp_path):
    calls = []
    def policies(profile, doc):
        calls.append((profile['evaluation']['school'], doc['url']))
        return trusted_policy()
    scorer, _, requests = engine(tmp_path, [item(score=5)], policies=policies)
    profile = dict(PROFILE, goals='计划升学保研', evaluation={'ai_consent':True,'school': '合成测试学校'})
    result = scorer.evaluate_batch(profile, [document()], 'a'*32)['article:1']
    assert result['dimensions'][3]['score'] == 5 and result['total'] == 100
    assert result['advancement'] == trusted_policy()
    assert calls == [('合成测试学校', 'https://example.org/a')]
    assert 'synthetic-reviewed-policy' in json.loads(requests[0].data)['messages'][0]['content']


@pytest.mark.parametrize('status', ['not_counted', 'experience'])
def test_other_trusted_policy_states_do_not_promote_award_rating(tmp_path, status):
    scorer, _, _ = engine(tmp_path, [item(score=5)], policies=lambda *_: trusted_policy(status))
    result = scorer.evaluate_batch(dict(PROFILE, goals='保研'), [document()], 'a'*32)['article:1']
    assert result['advancement']['status'] == status and result['dimensions'][3]['score'] == 3


@pytest.mark.parametrize('kind', ['none', 'exception', 'extra', 'unsafe', 'insecure_url', 'false_guarantee'])
def test_unmatched_or_invalid_operator_policy_stays_pending(tmp_path, kind):
    def policies(*_):
        if kind == 'none': return None
        if kind == 'exception': raise RuntimeError('private operator configuration')
        if kind == 'extra': return trusted_policy(official=True)
        if kind == 'unsafe': return trusted_policy(reason='synthetic-direction-credential')
        if kind == 'insecure_url': return trusted_policy(source_url='http://example.edu/policy')
        return trusted_policy(reason='保证推免录取')
    scorer, _, _ = engine(tmp_path, [item(score=5)], policies=policies)
    result = scorer.evaluate_batch(dict(PROFILE, goals='升学'), [document()], 'a'*32)['article:1']
    assert result['advancement']['status'] == 'pending' and result['advancement']['policy_id'] is None
    assert result['dimensions'][3]['score'] == 3 and result['total'] == 96
    assert 'private operator' not in json.dumps(result)


def test_no_advancement_intent_remains_not_applicable_with_policy_provider(tmp_path):
    scorer, _, _ = engine(tmp_path, [item(score=5)], policies=lambda *_: trusted_policy())
    result = scorer.evaluate_batch(PROFILE, [document()], 'a'*32)['article:1']
    assert result['advancement']['status'] == 'not_applicable' and result['dimensions'][3]['score'] == 3


@pytest.mark.parametrize('claim', ['用户已获奖', '用户已获一等奖', '无需审核直接获得推免资格'])
def test_reviewed_policy_does_not_certify_awards_already_received_or_guarantees(tmp_path, claim):
    scorer, _, _ = engine(tmp_path, [item(score=5)], policies=lambda *_: trusted_policy(reason=claim))
    result = scorer.evaluate_batch(dict(PROFILE, goals='保研'), [document()], 'a'*32)['article:1']
    assert result['advancement']['status'] == 'pending' and result['dimensions'][3]['score'] == 3
