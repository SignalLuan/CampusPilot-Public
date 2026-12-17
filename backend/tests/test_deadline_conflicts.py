from app.services import _application_cutoff, _deadline_conflict
from conftest import annotation, deadline

def entry(value):
    return {'kind':'application_registration','date':value,'normalized_at':None}

def test_explicit_conflicting_deadlines_are_not_silently_selected():
    values=[entry('2025-01-22'),entry('2025-01-25')]
    assert _deadline_conflict(values,['官网与附件的报名截止日期不一致，需核验。'])
    assert not _deadline_conflict(values,['两个校区分别报名，未发现日期冲突。'])
    assert not _deadline_conflict(values,[])
    assert not _deadline_conflict([entry('2025-01-22')],['其他事项存在冲突。'])

def test_unread_materials_do_not_negate_deadline_conflicts_in_another_clause():
    assert _deadline_conflict([entry('2025-01-22'),entry('2025-01-25')],['没有读取附件内部字段；官网与附件报名截止日期不一致，需核验。'])

def test_event_time_conflict_does_not_turn_valid_campus_deadlines_into_a_conflict():
    assert not _deadline_conflict([entry('2025-01-22'),entry('2025-01-25')],['活动时间与附件不一致；两个校区报名截止分别为1月22日与1月25日。'])

def test_api_shows_unknown_summary_and_preserves_both_conflicting_dates(public_data):
    document=annotation()
    document['deadlines']=[deadline('2025-01-22'),deadline('2025-01-25')]
    document['review_notes']=['官网与附件的报名截止日期不一致，需核验。']
    public_data.add(extraction=document)
    result=public_data.client().get('/api/v1/opportunities/synthetic_001').json()
    assert result['item']['deadline_conflict'] is True
    assert result['item']['application_deadline'] is None
    assert result['item']['temporal_status']=='unknown'
    assert [d['date'] for d in result['extraction']['deadlines']]==['2025-01-22','2025-01-25']
