"""Model request contracts use synthetic pictures and no network."""
import base64
import io
import json
import uuid

import pytest
from PIL import Image
from app.personal.scoring import DIMENSIONS, PRESETS
from test_assistant import setup_assistant


def picture():
    out = io.BytesIO()
    Image.new('RGB', (12, 8), 'red').save(out, format='PNG')
    return {'name': 'chart.png', 'data_url': 'data:image/png;base64,' + base64.b64encode(out.getvalue()).decode()}


def context(**changes):
    return {'question': '每篇报告的评分标准和权重是什么？', 'notices': [], 'history': [],
            'profile': None, 'facts': {}, 'rating_references': [], **changes}


def application(payload):
    for message in payload['messages']:
        if message['role'] == 'system' and message['content'].startswith('{'):
            value = json.loads(message['content'])
            if 'application' in value:
                return value['application']
    return {}


def test_ordinary_chat_receives_real_public_scoring_rules_without_profile(tmp_path):
    service, _, _, sent, _ = setup_assistant(tmp_path, transport=lambda _: '六维评分。'.encode())
    service.generator.generate_text(context(), uuid.uuid4().hex, on_delta=lambda _: None)
    knowledge = application(sent[0])
    assert knowledge.get('name') == 'CampusPilot'
    assert [d['id'] for d in knowledge['scoring']['dimensions']] == list(DIMENSIONS)
    assert knowledge['scoring']['presets']['balanced'] == dict(zip(DIMENSIONS, PRESETS['balanced']))
    assert knowledge['scoring']['score_range'] == [1, 5]
    assert '初评' in json.dumps(knowledge, ensure_ascii=False)
    assert '课程' in sent[0]['messages'][0]['content']
    assert not any('本人自愿提供' in str(m['content']) for m in sent[0]['messages'])


def test_native_current_and_historical_images_are_user_content_not_system_text(tmp_path):
    service, _, _, sent, _ = setup_assistant(tmp_path, transport=lambda _: b'answer')
    image = picture()
    service.generator.generate_text(context(images=[image], history=[
        {'question': '上一张图', 'answer': ['红色方块'], 'images': [image]}
    ]), uuid.uuid4().hex, on_delta=lambda _: None)
    image_messages = [m for m in sent[0]['messages'] if isinstance(m['content'], list)]
    assert len(image_messages) == 2
    assert all(m['role'] == 'user' for m in image_messages)
    assert all(m['content'][1] == {'type': 'image_url', 'image_url': {'url': image['data_url']}} for m in image_messages)
    assert all('base64,' not in m['content'] for m in sent[0]['messages'] if m['role'] == 'system')


def test_optional_thinking_changes_the_request_but_keeps_final_text_stream(tmp_path):
    service, _, _, sent, _ = setup_assistant(tmp_path, transport=lambda _: b'answer')
    for enabled in (False, True):
        chunks = []
        service.generator.generate_text(context(thinking=enabled), uuid.uuid4().hex, on_delta=chunks.append)
        assert chunks == ['answer']
        assert sent[-1]['thinking']['type'] == ('enabled' if enabled else 'disabled')
        assert sent[-1]['stream'] is True
    assert sent[-1]['reasoning_effort'] == 'high' and sent[-1]['max_tokens'] >= 8192


def test_public_rules_do_not_implicitly_read_personal_preferences(tmp_path):
    reads = []
    def profile(owner):
        reads.append(owner)
        return {'version': 'profile-v1', 'profile': {'goals': 'PRIVATE_GOAL',
            'evaluation': {'priority': 'growth'}}}
    service, (owner, _), _, sent, _ = setup_assistant(tmp_path, profiles=profile, transport=lambda _: b'answer')
    chat = service.create(owner, [])
    turn = service.begin_direct(owner, chat['id'], uuid.uuid4().hex, 'Explain site scoring')
    service.run_direct(owner, chat['id'], turn['id'], lambda _: None)
    assert reads == [] and 'PRIVATE_GOAL' not in json.dumps(sent)
    assert application(sent[0])['scoring']['presets']['growth'] == dict(zip(DIMENSIONS, PRESETS['growth']))
    service.update(owner, chat['id'], {'use_profile': True})
    turn = service.begin_direct(owner, chat['id'], uuid.uuid4().hex, 'Use my preferences')
    service.run_direct(owner, chat['id'], turn['id'], lambda _: None)
    assert reads and any('PRIVATE_GOAL' in str(m['content']) for m in sent[-1]['messages'] if m['role'] == 'user')
    assert all('PRIVATE_GOAL' not in m['content'] for m in sent[-1]['messages'] if m['role'] == 'system')


def test_selected_notice_and_picture_share_native_request_with_citation_contract(tmp_path):
    service, _, documents, sent, _ = setup_assistant(tmp_path, transport=lambda _: json.dumps(
        {'paragraphs': [{'kind': 'message', 'text': '图中是红色方块。', 'citations': []}]}
    ).encode())
    document = documents['reference:a']
    document['fingerprint'] = 'f' * 64
    answer = service.generator.generate(context(notices=[document], images=[picture()], thinking=True), uuid.uuid4().hex)
    assert answer['paragraphs'][0]['text'] == '图中是红色方块。'
    parts = sent[0]['messages'][-1]['content']
    assert isinstance(parts, list) and parts[1]['type'] == 'image_url'
    public_input = json.loads(parts[0]['text'])
    assert public_input['notices'][0]['units'][0]['id'] == 'n1u1'
    assert 'base64,' not in parts[0]['text']
    assert application(sent[0])['scoring']['presets']


def test_remote_image_urls_are_never_sent_to_the_model(tmp_path):
    service, _, _, sent, _ = setup_assistant(tmp_path, transport=lambda _: b'answer')
    with pytest.raises(ValueError):
        service.generator.generate_text(context(images=[{'name': 'x', 'data_url': 'https://localhost/private'}]), uuid.uuid4().hex, on_delta=lambda _: None)
    assert sent == []


def test_thinking_tool_continuation_keeps_reasoning_only_in_transient_requests(tmp_path):
    calls = []
    def transport(payload):
        calls.append(payload)
        name = 'read_selected_notices' if len(calls) == 1 else 'propose_plan'
        arguments = {} if len(calls) == 1 else {'title': '核对后准备', 'tasks': [{'title': '阅读通知', 'notes': '核对条件'}]}
        return json.dumps({'reasoning_content': 'TRANSIENT_REASONING_SENTINEL', 'tool_calls': [{
            'id': 'call-' + str(len(calls)), 'type': 'function',
            'function': {'name': name, 'arguments': json.dumps(arguments, ensure_ascii=False)}}]}).encode()
    service, _, documents, _, _ = setup_assistant(tmp_path, transport=transport)
    result = service.generator.generate_plan(context(notices=[documents['reference:a']], thinking=True),
        uuid.uuid4().hex, lambda name, args: {'draft_id': 'f' * 32} if name == 'propose_plan' else {'notices': []})
    assert len(calls) == 2 and all(call['thinking']['type'] == 'enabled' for call in calls)
    continuation = next(m for m in calls[1]['messages'] if m['role'] == 'assistant')
    assert continuation['reasoning_content'] == 'TRANSIENT_REASONING_SENTINEL'
    assert 'TRANSIENT_REASONING_SENTINEL' not in json.dumps(result)
    assert result['pending_action_id'] == 'f' * 32


def test_thinking_stream_drops_reasoning_and_validates_its_type(monkeypatch):
    from app.assistant.streaming import stream_text
    from app.importing.activity import ActivityFailure
    class Response:
        def __init__(self, reasoning):
            self.lines = iter([
                ('data: ' + json.dumps({'choices': [{'delta': {'reasoning_content': reasoning}}]}) + '\n').encode(),
                b'data: {"choices":[{"delta":{"content":"answer"}}]}\n',
                b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n', b'data: [DONE]\n'])
        def readline(self, _): return next(self.lines, b'')
        def __enter__(self): return self
        def __exit__(self, *args): pass
    class Opener:
        def __init__(self, reasoning): self.reasoning = reasoning
        def open(self, *args, **kwargs): return Response(self.reasoning)
    monkeypatch.setattr('app.assistant.streaming.urllib.request.build_opener', lambda *a: Opener('private reasoning'))
    assert list(stream_text(object())) == ['answer']
    monkeypatch.setattr('app.assistant.streaming.urllib.request.build_opener', lambda *a: Opener({'invalid': True}))
    with pytest.raises(ActivityFailure): list(stream_text(object()))
