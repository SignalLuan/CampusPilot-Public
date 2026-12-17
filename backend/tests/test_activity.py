import json

import pytest

from app.importing.models import ImportReport
from app.importing.service import ImportService
from test_imports import FixtureFetch, URL


def report(text='篮球赛报名截止11月30日。不得重复报名。'):
    from app.importing.models import Body
    return ImportReport(id='a'*32, status='running', source_url=URL, created_at='2026-11-26', updated_at='2026-11-26', body=Body(status='read', text=text))


def response_payload():
    return {'title': '篮球赛', 'summary': '报名截止11月30日。', 'sections': [
        {'id': 'overview', 'items': [{'text': '篮球赛', 'evidence': [{'source_id': 'body', 'excerpt': '篮球赛'}]}]},
        {'id': 'schedule', 'items': [{'text': '报名截止11月30日。', 'evidence': [{'source_id': 'body', 'excerpt': '报名截止11月30日。'}]}]},
        {'id': 'rules', 'items': [{'text': '不得重复报名。', 'evidence': [{'source_id': 'body', 'excerpt': '不得重复报名。'}]}]},
    ], 'warnings': []}


def generator(payload=None):
    """Exercise the legacy strict validator without a model/network protocol."""
    from app.importing.activity import ActivityGenerator, activity_state
    validator = ActivityGenerator(api_key='test-credential')
    class ValidationFixture:
        def generate(self, value):
            raw = json.loads(json.dumps(response_payload() if payload is None else payload))
            try:
                sources, incomplete = validator._sources(value)
                if validator._unsafe(raw) or validator._unsafe(sources):
                    raise ValueError('unsafe fixture')
                return validator._validate(raw, sources, incomplete)
            except Exception:
                return activity_state('failed', '来源证据校验失败。')
    return ValidationFixture()


def test_activity_groups_source_facts_and_preserves_unknown_fields():
    result = generator().generate(report())
    assert result.status == 'ready'
    assert [s.id for s in result.sections] == ['overview', 'schedule', 'eligibility', 'materials', 'application', 'costs', 'contact', 'rules']
    assert result.sections[1].items[0].text == '报名截止11月30日。'
    assert result.sections[-1].items[0].text == '不得重复报名。'
    assert result.sections[2].availability == 'not_stated'
    assert result.method == 'deepseek'


@pytest.mark.parametrize('change', ['excerpt', 'source', 'claim', 'key'])
def test_activity_rejects_unverifiable_or_secret_output(change):
    payload = response_payload()
    item = payload['sections'][0]['items'][0]
    if change == 'excerpt': item['evidence'][0]['excerpt'] = '凭空出现的规则'
    if change == 'source': item['evidence'][0]['source_id'] = 'https://attacker.invalid'
    if change == 'claim': item['text'] = '免报名费'
    if change == 'key': payload['warnings'] = ['test-credential']
    result = generator(payload).generate(report())
    assert result.status == 'failed'
    assert not result.sections[0].items
    assert 'test-credential' not in result.model_dump_json()


@pytest.mark.parametrize('source,quote', [
    ('提交材料：\n研究计划。', '提交材料：研究计划。'),
    ('截止时间\t2026年11月30日', '截止时间2026年11月30日'),
    ('报名\u00a0人数5至18人', '报名 人数5至18人'),
    ('请于 11 月 30 日前提交。', '请于11月30日前提交。'),
])
def test_whitespace_only_model_quote_restores_exact_source_characters(source, quote):
    payload = {'sections': [{'id': 'overview', 'items': [{'text': quote, 'evidence': [{'source_id': 'body', 'excerpt': quote}]}]}]}
    result = generator(payload).generate(report(source))
    assert result.status == 'ready'
    item = result.sections[0].items[0]
    assert item.text == source
    assert item.evidence[0].excerpt == source
    assert item.text in item.evidence[0].excerpt


@pytest.mark.parametrize('source,quote,source_id', [
    ('报名人数5人。', '报名人数6人。', 'body'),
    ('报名人数5人。', '报名名额5人。', 'body'),
    ('报名人数5人。', '报名人数5人！', 'body'),
    ('Contact SYSU', 'Contact sysu', 'body'),
    ('报名人数5人。', '报名人数5人。', 'wrong-source'),
    ('报名人数 5人。报名人数5 人。', '报名人数\t5人。', 'body'),
])
def test_whitespace_recovery_still_rejects_changed_or_ambiguous_facts(source, quote, source_id):
    payload = {'sections': [{'id': 'overview', 'items': [{'text': quote, 'evidence': [{'source_id': source_id, 'excerpt': quote}]}]}]}
    result = generator(payload).generate(report(source))
    assert result.status == 'failed'
    assert not any(section.items for section in result.sections)


def test_exact_quote_takes_priority_over_other_whitespace_equivalent_occurrence():
    source = '人数5人。人数 5 人。'
    payload = {'sections': [{'id': 'overview', 'items': [{'text': '人数5人。', 'evidence': [{'source_id': 'body', 'excerpt': '人数5人。'}]}]}]}
    result = generator(payload).generate(report(source))
    assert result.status == 'ready'
    assert result.sections[0].items[0].text == '人数5人。'


def test_item_is_restored_inside_larger_original_evidence_span():
    source = '注意：报名截止 11 月 30 日。\n逾期不受理。'
    payload = {'sections': [{'id': 'schedule', 'items': [{'text': '报名截止11月30日。',
        'evidence': [{'source_id': 'body', 'excerpt': '注意：报名截止11月30日。逾期不受理。'}]}]}]}
    result = generator(payload).generate(report(source))
    assert result.status == 'ready'
    item = result.sections[1].items[0]
    assert item.text == '报名截止 11 月 30 日。'
    assert item.evidence[0].excerpt == source


def test_multiple_evidence_cannot_restore_item_to_different_original_characters():
    source = '甲组：人数 5人。乙组：人数5 人。'
    payload = {'sections': [{'id': 'overview', 'items': [{'text': '人数5人。', 'evidence': [
        {'source_id': 'body', 'excerpt': '甲组：人数 5人。'},
        {'source_id': 'body', 'excerpt': '乙组：人数5 人。'},
    ]}]}]}
    result = generator(payload).generate(report(source))
    assert result.status == 'failed'


def test_activity_missing_key_or_body_never_sends_request():
    from app.importing.activity import ActivityGenerator
    def forbidden(request): pytest.fail('No request is permitted without key and readable source')
    assert ActivityGenerator(api_key='', transport=forbidden).generate(report()).status == 'unavailable'
    assert ActivityGenerator(api_key='test-credential', transport=forbidden).generate(report('')).status == 'unavailable'


def test_unread_material_and_input_truncation_prevent_false_absence():
    from app.importing.models import ImportResource
    data = report()
    data.resources.append(ImportResource(id='poster', url=URL+'/poster.png', scope='body', kind='image', read_state='failed'))
    result = generator().generate(data)
    assert result.sections[2].availability == 'needs_review'
    data = report('篮球赛' + '后续要求'*20000)
    result = generator().generate(data)
    assert result.sections[2].availability == 'needs_review'
    assert result.warnings


def test_visual_receipt_does_not_make_attachment_excerpt_complete_for_model():
    from app.importing.models import ImportResource
    data = report()
    data.resources.append(ImportResource(id='pdf', url=URL+'/rules.pdf', scope='attachment', kind='pdf',
        read_state='reviewed', text_excerpt='已核读的附件前缀，后续要求不在模型输入内。'))
    result = generator().generate(data)
    assert result.sections[2].availability == 'needs_review'


def test_model_failure_preserves_saved_body_and_never_repeats_on_get(tmp_path):
    from app.importing.activity import ActivityGenerator
    seen = []
    service = None
    def broken(request):
        saved = service.get(queued.id)
        assert saved.body.text == '篮球赛报名截止11月30日。不得重复报名。'
        assert saved.status == 'running' and saved.activity.status == 'pending'
        seen.append(request)
        raise RuntimeError('upstream test-credential internal error')
    service = ImportService(tmp_path, fetcher=FixtureFetch({URL: ('<div id="js_content">篮球赛报名截止11月30日。不得重复报名。</div>'.encode(), 'text/html')}), activity_generator=ActivityGenerator(api_key='test-credential', transport=broken))
    queued = service.create(URL)
    service.run(queued.id)
    saved = service.get(queued.id)
    assert saved.status == 'finished' and saved.body.status == 'read'
    assert saved.activity.status == 'failed'
    assert 'upstream' not in saved.model_dump_json()
    assert len(seen) == 1
    restarted = ImportService(tmp_path, fetcher=FixtureFetch({}), activity_generator=generator())
    assert restarted.get(queued.id).activity.status == 'failed'
    assert len(seen) == 1


def test_old_report_loads_without_triggering_activity(tmp_path):
    value = report().model_dump()
    value['status'] = 'finished'
    value.pop('activity', None)
    (tmp_path / ('a'*32+'.json')).write_text(json.dumps(value), encoding='utf-8')
    service = ImportService(tmp_path, fetcher=FixtureFetch({}))
    assert service.get('a'*32).activity is None


def test_request_is_json_only_fixed_destination_and_single_attempt():
    from app.importing.activity import ActivityGenerator
    seen = []
    def transport(request):
        seen.append(request)
        assert request.full_url == 'https://api.deepseek.com/chat/completions'
        payload = json.loads(request.data)
        assert payload['thinking'] == {'type': 'disabled'}
        assert payload['response_format'] == {'type': 'json_object'}
        assert payload['stream'] is False and payload['tool_choice'] == 'none'
        assert 'tools' not in payload
        assert 'test-credential' not in request.data.decode()
        raise TimeoutError('sensitive upstream diagnostic')
    value = ActivityGenerator(api_key='test-credential', transport=transport).generate(report())
    assert value.status == 'failed' and len(seen) == 1
    assert 'sensitive' not in value.model_dump_json()


def test_ocr_failure_does_not_erase_body(tmp_path):
    class BrokenOcr:
        def read(self, content, content_type): raise RuntimeError('internal OCR error')
    image = 'https://www.sysu.edu.cn/poster.png'
    service = ImportService(tmp_path, fetcher=FixtureFetch({URL: ('<div id="js_content">篮球赛<img src="/poster.png"></div>'.encode(), 'text/html'), image: (b'image', 'image/png')}), image_reader=BrokenOcr(), activity_generator=generator())
    queued = service.create(URL); service.run(queued.id)
    saved = service.get(queued.id)
    assert saved.body.status == 'read' and saved.body.text == '篮球赛'
    assert saved.status == 'finished'
    assert saved.resources[0].read_state == 'fetched'
    assert any(g.code == 'ocr_failed' for g in saved.gaps)


def test_image_words_enter_report_and_empty_ocr_is_not_visual_review(tmp_path):
    from app.importing.image_text import ImageText
    from app.importing.service import resource_id
    image = 'https://www.sysu.edu.cn/poster.png'
    blank = 'https://www.sysu.edu.cn/decoration.png'
    class Ocr:
        def read(self, content, content_type):
            return ImageText('每队5至18人。', 'text') if content == b'words' else ImageText('', 'no_text')
    payload = response_payload()
    payload['sections'].append({'id': 'eligibility', 'items': [{'text': '每队5至18人。', 'evidence': [{'source_id': resource_id(image), 'excerpt': '每队5至18人。'}]}]})
    html = '<div id="js_content">篮球赛报名截止11月30日。不得重复报名。<img src="/poster.png"><img src="/decoration.png"></div>'
    service = ImportService(tmp_path, fetcher=FixtureFetch({URL: (html.encode(), 'text/html'), image: (b'words', 'image/png'), blank: (b'blank', 'image/png')}), image_reader=Ocr(), activity_generator=generator(payload))
    queued = service.create(URL); service.run(queued.id)
    saved = service.get(queued.id)
    assert saved.activity.status == 'ready'
    assert saved.activity.sections[2].items[0].text == '每队5至18人。'
    assert saved.resources[0].content_role == 'text' and saved.resources[0].read_state == 'text_extracted'
    assert saved.resources[1].ocr_text == '' and saved.resources[1].content_role == 'unknown'
    assert saved.resources[1].read_state == 'fetched'
    assert not any(g.resource_id == saved.resources[1].id and g.code == 'media_review_pending' for g in saved.gaps)
    assert saved.activity.sections[3].availability == 'needs_review'
    assert any(g.resource_id == saved.resources[1].id and g.code == 'image_visual_review_pending' for g in saved.gaps)


def test_ocr_does_not_start_when_remaining_phase_cannot_fit_child_budget(tmp_path, monkeypatch):
    from app.importing import service as service_module
    from app.importing.models import ImportResource
    class NoCall:
        def read(self, *_):
            pytest.fail('OCR started despite insufficient remaining phase budget')
    importer = ImportService(tmp_path, image_reader=NoCall())
    value = report()
    image = ImportResource(id='poster', url='https://www.sysu.edu.cn/poster.png', kind='image', scope='body')
    ticks = iter([0, 65])
    monkeypatch.setattr(service_module.time, 'monotonic', lambda: next(ticks, 65))
    importer._read_images(value, [(image, b'synthetic', 'image/png')], {})
    assert any(g.code == 'ocr_time_limit' and g.resource_id == 'poster' for g in value.gaps)


def test_empty_ocr_alone_cannot_make_coverage_reviewed(tmp_path):
    from app.importing.image_text import ImageText
    class Ocr:
        def read(self, content, content_type): return ImageText('', 'no_text')
    image = 'https://www.sysu.edu.cn/poster.png'
    service = ImportService(tmp_path, fetcher=FixtureFetch({URL: (b'<div id="js_content">Notice<img src="/poster.png"></div>', 'text/html'), image: (b'blank', 'image/png')}), image_reader=Ocr(), activity_generator=generator())
    queued = service.create(URL); service.run(queued.id)
    saved = service.get(queued.id)
    assert saved.coverage_status == 'needs_review'
    assert saved.resources[0].read_state == 'fetched'
    assert any(g.code == 'image_visual_review_pending' for g in saved.gaps)


def test_restart_marks_pending_activity_interrupted_without_model_call(tmp_path):
    from app.importing.activity import activity_state
    pending = report()
    pending.activity = activity_state('pending')
    (tmp_path / ('a'*32+'.json')).write_text(pending.model_dump_json(), encoding='utf-8')
    class Forbidden:
        def generate(self, value): pytest.fail('Restart and GET must not generate reports')
    service = ImportService(tmp_path, fetcher=FixtureFetch({}), activity_generator=Forbidden())
    saved = service.get('a'*32)
    assert saved.status == 'interrupted'
    assert saved.activity.status == 'failed'
    assert any('中断' in warning for warning in saved.activity.warnings)
    assert saved.body.text == '篮球赛报名截止11月30日。不得重复报名。'


def test_poster_only_html_can_generate_from_body_image_without_claiming_body_read(tmp_path):
    from app.importing.image_text import ImageText
    from app.importing.service import resource_id
    image = 'https://www.sysu.edu.cn/poster.png'
    class Ocr:
        def read(self, content, content_type): return ImageText('篮球赛报名截止11月30日。不得重复报名。', 'text')
    payload = response_payload()
    for section in payload['sections']:
        for item in section['items']:
            item['evidence'][0]['source_id'] = resource_id(image)
    service = ImportService(tmp_path, fetcher=FixtureFetch({URL: (b'<div id="js_content"><img src="/poster.png"></div>', 'text/html'), image: (b'words', 'image/png')}), image_reader=Ocr(), activity_generator=generator(payload))
    queued = service.create(URL); service.run(queued.id)
    saved = service.get(queued.id)
    assert saved.body.status == 'failed' and saved.body.text == ''
    assert saved.body.selector == '#js_content'
    assert saved.activity.status == 'ready' and len(saved.activity.sections) == 8
    assert saved.activity.sections[-1].items[0].text == '不得重复报名。'
    assert saved.coverage_status == 'body_unavailable'


@pytest.mark.parametrize('status,scope,selector', [('blocked', 'body', '#js_content'), ('failed', 'page', '#js_content'), ('failed', 'body', None)])
def test_ocr_never_bypasses_blocked_or_unrecognized_source(status, scope, selector):
    from app.importing.activity import ActivityGenerator
    from app.importing.models import ImportResource
    value = report('')
    value.body.status = status
    value.body.selector = selector
    value.body.acquisition_method = 'bounded_http'
    value.resources.append(ImportResource(id='poster', url=URL+'/poster.png', scope=scope, kind='image', ocr_text='篮球赛', content_role='text'))
    def forbidden(request): pytest.fail('Untrusted source must not reach model')
    assert ActivityGenerator(api_key='test-credential', transport=forbidden).generate(value).status == 'unavailable'


@pytest.mark.parametrize('override,expected',[(None,'deepseek-flash'),('','deepseek-flash'),('  ','deepseek-flash'),(' deepseek-v4-pro ','deepseek-v4-pro')])
def test_model_environment_empty_override_uses_default(monkeypatch,override,expected):
    from app.importing.activity import ActivityGenerator
    if override is None:monkeypatch.delenv('DEEPSEEK_MODEL',raising=False)
    else:monkeypatch.setenv('DEEPSEEK_MODEL',override)
    assert ActivityGenerator(api_key='')._model==expected
