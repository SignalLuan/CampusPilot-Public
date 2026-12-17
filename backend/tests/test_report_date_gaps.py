"""A dated line the report never cited is kept verbatim instead of disappearing.

TRIAL-001: the four/six-level notice stated CET-SET4 on 11月21日 and CET-SET6 on 11月22日.
The model never selected those units, so all eight sections dropped them and only a generic
"存在未归类原文片段" warning remained. These tests use minimal synthetic text.
"""
import json

from app.importing.activity import ActivityGenerator
from app.importing.public import public_report
from test_activity import report

TEXT = (
    '报名流程\n'
    '报名缴费：9月15日12:00至9月28日17:00。\n'
    '笔试时间：12月12日。\n'
    '英语四级口语考试（CET-SET4）：11月21日\n'
    '英语六级口语考试（CET-SET6）：11月22日\n'
)


def generated(text=TEXT, cited=('u0001', 'u0002', 'u0003')):
    """Run the real generator against a stub transport that cites only the given units."""
    def transport(request):
        return json.dumps({'sections': [{'id': 'application', 'unit_ids': list(cited)}]}).encode()
    value = report(text)
    value.activity = ActivityGenerator(api_key='test-credential', transport=transport).generate(value)
    assert value.activity.status == 'ready'
    return value


def gaps(value):
    return public_report(value)['activity'].get('uncovered_dates', [])


def test_an_uncited_exam_date_is_kept_verbatim_with_its_evidence():
    value = generated()
    kept = gaps(value)
    assert [entry['text'].strip() for entry in kept] == [
        '英语四级口语考试（CET-SET4）：11月21日',
        '英语六级口语考试（CET-SET6）：11月22日',
    ]
    for entry in kept:
        assert entry['evidence'][0]['source_id'] == 'body'
        assert entry['evidence'][0]['excerpt'].strip() == entry['text'].strip()
        # No year, timezone or other fact is invented: the text is a slice of the source.
        assert entry['text'].strip() in TEXT


def test_a_date_the_report_already_cited_is_not_listed_twice():
    value = generated(cited=('u0001', 'u0002', 'u0003', 'u0004', 'u0005'))
    assert gaps(value) == []


def test_a_line_without_a_date_stays_in_the_generic_warning_only():
    value = generated(text='报名通知\n仅限本科生。\n笔试时间：12月12日。\n', cited=('u0001', 'u0003'))
    assert gaps(value) == []
    assert any('未归类' in warning for warning in value.activity.warnings)


def test_the_count_of_kept_dates_is_bounded():
    text = '通知\n' + ''.join(f'第{n}场考试：11月{n}日\n' for n in range(10, 20))
    value = generated(text=text, cited=('u0001',))
    kept = gaps(value)
    assert len(kept) == 6
    assert all(entry['text'].strip().startswith('第') for entry in kept)


def test_a_failed_report_has_no_date_gap_projection():
    value = report('通知\n考试：11月21日\n')
    from app.importing.activity import activity_state
    value.activity = activity_state('failed', '模型服务暂时限流')
    assert gaps(value) == []
