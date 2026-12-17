"""Readable summaries retain immutable evidence and refuse invented numbers."""
import json
from app.importing.activity import ActivityGenerator
from test_activity import report

TEXT='智能体工作坊\n帮助教师使用AI辅助教学。\n活动时间\n11月02日\n15:00-16:30\n活动地点\n广州校区东校园\n环境科学工程学院A206\n线下工作坊\n仅限本校教师，须自带电脑。\n'

def payload():
    return {'sections':[{'id':'overview','unit_ids':['u0001','u0002']},{'id':'schedule','unit_ids':['u0004','u0005','u0007','u0008','u0009']}], 'key_points':[
        {'section_id':'overview','text':'通过智能体工作坊，帮助教师使用AI辅助教学。','unit_ids':['u0001','u0002']},
        {'section_id':'schedule','text':'11月2日 15:00–16:30','unit_ids':['u0004','u0005']},
        {'section_id':'schedule','text':'广州校区东校园环境科学工程学院A206 · 线下工作坊','unit_ids':['u0007','u0008','u0009']},
        {'section_id':'eligibility','text':'仅限本校教师，须自带电脑。','unit_ids':['u0010']}]}

def run(value):
    calls=[]
    def transport(request):calls.append(request);return json.dumps(value,ensure_ascii=False).encode()
    return ActivityGenerator(api_key='test-credential',transport=transport).generate(report(TEXT)),calls

def test_single_request_produces_one_sentence_overview_and_two_combined_schedule_lines():
    result,calls=run(payload())
    assert result.status=='ready'
    assert len(calls)==1
    assert len(result.sections[0].key_points)==1
    assert [p.text for p in result.sections[1].key_points]==['11月2日 15:00–16:30','广州校区东校园环境科学工程学院A206 · 线下工作坊']
    assert len(result.sections[1].key_points[0].evidence)==2
    assert result.sections[1].key_points[0].evidence[0].excerpt=='11月02日\n'
    assert len(result.sections[1].items)==5


def test_bad_summary_does_not_erase_verified_originals_or_publish_invented_time():
    value=payload();value['key_points'][1]['text']='2027年11月2日 13:00–16:30'
    result,_=run(value)
    assert result.status=='ready'
    assert not result.sections[1].key_points
    assert '2027' not in result.model_dump_json()
    assert any('摘要' in warning for warning in result.warnings)
    assert result.sections[1].items


def test_made_up_summary_reference_is_not_published():
    value=payload();value['key_points'][0]['unit_ids']=['unknown']
    result,_=run(value)
    assert result.status=='ready' and not result.sections[0].key_points
    assert result.sections[1].key_points


def test_qualification_summary_cannot_drop_restriction_or_obligation():
    value=payload();value['key_points'][-1]['text']='本校教师可以参加。'
    result,_=run(value)
    assert result.status=='ready' and not result.sections[2].key_points
    assert result.sections[2].items[0].text=='仅限本校教师，须自带电脑。\n'


def test_legacy_reference_protocol_remains_readable_without_summary():
    value=payload();value.pop('key_points')
    result,_=run(value)
    assert result.status=='ready'
    assert result.sections[1].key_points is None
