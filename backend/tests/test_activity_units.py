"""The model can classify immutable source units; it cannot write facts."""
import json
import urllib.error

import pytest

from app.importing.activity import ActivityGenerator
from test_activity import report


def run_response(value, *, text='报名要求\n仅限本科生。\n每队5至18人。\n'):
    calls = []
    def transport(request):
        calls.append(request)
        return value if isinstance(value, bytes) else json.dumps(value).encode()
    return ActivityGenerator(api_key='test-credential', transport=transport).generate(report(text)), calls


def test_references_restore_original_table_whitespace_and_source_order():
    text = '报名要求\n仅限\t本科生。\n每队5至18人。\n'
    calls = []
    def transport(request):
        calls.append(request)
        payload = json.loads(request.data)
        data = json.loads(payload['messages'][1]['content'])
        assert [(u['id'], u['source_id'], u['text']) for u in data['units']] == [
            ('u0001', 'body', '报名要求\n'), ('u0002', 'body', '仅限\t本科生。\n'), ('u0003', 'body', '每队5至18人。\n')]
        return json.dumps({'title_unit_id': 'u0001', 'sections': [{'id': 'eligibility', 'unit_ids': ['u0003', 'u0002', 'u0002']}]}).encode()
    result = ActivityGenerator(api_key='test-credential', transport=transport).generate(report(text))
    assert result.status == 'ready' and len(calls) == 1
    assert result.title == '报名要求'
    items = result.sections[2].items
    assert [item.text for item in items] == ['仅限\t本科生。\n', '每队5至18人。\n']
    assert all(item.text == item.evidence[0].excerpt and item.evidence[0].source_id == 'body' for item in items)
    assert result.sections[3].availability == 'needs_review'
    assert any('未归类' in warning for warning in result.warnings)


def test_unit_length_count_and_input_limits_are_enforced_before_request():
    text = '甲'*4500 + '\n' + '\n'.join('行'+str(n) for n in range(800))
    def transport(request):
        data = json.loads(json.loads(request.data)['messages'][1]['content'])
        units = data['units']
        assert len(units) == 600
        assert all(0 < len(unit['text']) <= 4000 and unit['text'] in text for unit in units)
        return json.dumps({'sections': [{'id': 'overview', 'unit_ids': [units[0]['id']]}]}).encode()
    result = ActivityGenerator(api_key='test-credential', transport=transport).generate(report(text))
    assert result.status == 'ready'
    assert result.sections[0].items[0].text == '甲'*4000
    assert result.sections[1].availability == 'needs_review'
    assert result.warnings


def test_body_character_cap_is_preserved_in_unit_protocol():
    def transport(request):
        units = json.loads(json.loads(request.data)['messages'][1]['content'])['units']
        assert sum(len(unit['text']) for unit in units) == 60000
        return b'{"sections":[{"id":"overview","unit_ids":["u0001"]}]}'
    result = ActivityGenerator(api_key='test-credential', transport=transport).generate(report('甲'*60001))
    assert result.status == 'ready' and result.sections[1].availability == 'needs_review'


def test_unknown_reference_is_never_rendered_and_has_fixed_warning():
    result, calls = run_response({'sections': [{'id': 'overview', 'unit_ids': ['u0001', 'made-up-private-sentinel']} ]})
    assert result.status == 'ready' and len(calls) == 1
    assert result.sections[0].items[0].text == '报名要求\n'
    assert 'made-up-private-sentinel' not in result.model_dump_json()
    assert any('无效引用' in warning for warning in result.warnings)
    assert result.sections[1].availability == 'needs_review'


@pytest.mark.parametrize('value,warning_fragment', [
    (b'{bad upstream private-sentinel', 'JSON'),
    ({'sections': [{'id': 'overview', 'unit_ids': ['invented']} ]}, '引用'),
    ({'sections': [{'id': 'overview', 'unit_ids': ['test-credential']} ]}, '敏感'),
    ({'sections': [{'id': 'overview', 'items': [{'text': 'made-up-private-sentinel'}]}]}, '结构'),
    ({'sections': [{'id': 'overview', 'unit_ids': [1]}]}, '结构'),
])
def test_invalid_protocol_fails_with_safe_reason(value, warning_fragment):
    result, calls = run_response(value)
    assert result.status == 'failed' and len(calls) == 1
    assert not any(section.items for section in result.sections)
    assert any(warning_fragment in warning for warning in result.warnings)
    assert 'private-sentinel' not in result.model_dump_json()
    assert 'test-credential' not in result.model_dump_json()


def test_http_error_has_safe_fixed_reason_and_no_retry():
    calls = []
    def transport(request):
        calls.append(request)
        raise urllib.error.HTTPError(request.full_url, 503, 'private-sentinel', {}, None)
    result = ActivityGenerator(api_key='test-credential', transport=transport).generate(report())
    assert result.status == 'failed' and len(calls) == 1
    assert any('网络' in warning for warning in result.warnings)
    assert 'private-sentinel' not in result.model_dump_json()


def test_selected_ocr_unit_keeps_its_own_resource_evidence_source():
    from app.importing.models import ImportResource
    value = report('活动公告\n')
    value.resources.append(ImportResource(id='poster-id', url=value.source_url+'/poster.png', scope='body',
        kind='image', ocr_text='仅限\t本科生。\n', content_role='text', read_state='text_extracted'))
    def transport(request):
        units = json.loads(json.loads(request.data)['messages'][1]['content'])['units']
        assert units[1] == {'id': 'u0002', 'source_id': 'poster-id', 'text': '仅限\t本科生。\n'}
        return b'{"sections":[{"id":"eligibility","unit_ids":["u0002"]}]}'
    result = ActivityGenerator(api_key='test-credential', transport=transport).generate(value)
    assert result.status == 'ready'
    assert result.sections[2].items[0].evidence[0].source_id == 'poster-id'
    assert result.sections[2].items[0].evidence[0].excerpt == value.resources[0].ocr_text


def test_stop_reason_length_has_fixed_truncation_failure(monkeypatch):
    import app.importing.activity as module
    class Response:
        def __init__(self): self.sent = False
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read1(self, size):
            if self.sent: return b''
            self.sent = True
            return b'{"choices":[{"finish_reason":"length","message":{"content":"private-sentinel"}}]}'
    class Opener:
        def open(self, request, timeout): return Response()
    monkeypatch.setattr(module.urllib.request, 'build_opener', lambda *args: Opener())
    result = ActivityGenerator(api_key='test-credential').generate(report())
    assert result.status == 'failed'
    assert any('截断' in warning for warning in result.warnings)
    assert 'private-sentinel' not in result.model_dump_json()


def test_unused_display_metadata_cannot_discard_valid_immutable_references():
    result, calls = run_response({'title': 'private-sentinel invented title', 'warnings': ['private-sentinel'],
        'sections': [{'id': 'overview', 'title': 'private-sentinel heading', 'unit_ids': ['u0001']}]})
    assert result.status == 'ready' and len(calls) == 1
    assert result.sections[0].items[0].text == '报名要求\n'
    assert 'private-sentinel' not in result.model_dump_json()
    assert any('附加字段' in warning for warning in result.warnings)
    assert result.sections[1].availability == 'needs_review'


def test_invalid_optional_title_does_not_destroy_grounded_sections():
    result, calls = run_response({'title_unit_id': ['u0001'], 'summary_unit_id': 3,
        'sections': [{'id': 'eligibility', 'unit_ids': ['u0002', 'u0003']}]})
    assert result.status == 'ready' and len(calls) == 1
    assert result.title is None and result.summary is None
    assert [item.text for item in result.sections[2].items] == ['仅限本科生。\n', '每队5至18人。\n']
    assert any('标题或概述引用' in warning for warning in result.warnings)


@pytest.mark.parametrize('value,reason', [
    ([], '顶层'),
    ({'sections': {}}, '章节列表'),
    ({'sections': [{'id': 'overview', 'items': []}]}, '片段编号'),
    ({'sections': [{'id': ['overview'], 'unit_ids': ['u0001']}]}, '章节编号'),
    ({'sections': [{'id': 'overview', 'unit_ids': [1]}]}, '片段编号'),
])
def test_structure_failures_explain_fixed_stage_without_echoing_output(value, reason):
    result, calls = run_response(value)
    assert result.status == 'failed' and len(calls) == 1
    assert any(reason in warning for warning in result.warnings)
    assert not any(section.items for section in result.sections)


def test_ignored_metadata_still_passes_secret_screening():
    result, calls = run_response({'title': 'test-credential',
        'sections': [{'id': 'overview', 'unit_ids': ['u0001']}]})
    assert result.status == 'failed' and len(calls) == 1
    assert 'test-credential' not in result.model_dump_json()
