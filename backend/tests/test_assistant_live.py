import json,uuid
import pytest
from test_assistant import setup_assistant
from app.assistant.service import AssistantError

def test_pin_roundtrip_sort_and_private_ownership(tmp_path):
    service,(a,b),_,_,_=setup_assistant(tmp_path)
    first=service.create(a,[]);second=service.create(a,[])
    original_revision=first['revision']
    first=service.update(a,first['id'],{'pinned':True})
    assert first['pinned'] is True and first['revision']==original_revision
    assert service.list(a)[0]['id']==first['id']
    with pytest.raises(AssistantError):service.update(b,first['id'],{'pinned':False})
    assert service.update(a,first['id'],{'pinned':False})['pinned'] is False
    assert len(service.list(a))==2

def test_direct_chat_streams_plain_greeting_without_json_or_queue(tmp_path):
    service,(owner,_),_,sent,budget=setup_assistant(tmp_path,transport=lambda _: '你好，很高兴见到你。'.encode())
    chat=service.create(owner,[])
    turn=service.begin_direct(owner,chat['id'],uuid.uuid4().hex,'您好',expected_revision=chat['revision'])
    assert turn['status']=='running'
    events=[]
    service.run_direct(owner,chat['id'],turn['id'],events.append)
    saved=service.get(owner,chat['id'])['turns'][0]
    assert saved['status']=='finished'
    assert saved['answer']['paragraphs'][0]['text']=='你好，很高兴见到你。'
    assert ''.join(events)=='你好，很高兴见到你。'
    assert budget.stats()['used']==1
    assert 'response_format' not in sent[0]

def test_direct_chat_never_waits_for_background_job(tmp_path):
    service,(owner,_),_,sent,budget=setup_assistant(tmp_path,transport=lambda _:b'Hello')
    chat=service.create(owner,[])
    with budget.work_slot():
        turn=service.begin_direct(owner,chat['id'],uuid.uuid4().hex,'Hello')
        service.run_direct(owner,chat['id'],turn['id'],lambda _:None)
    assert service.get(owner,chat['id'])['turns'][0]['status']=='finished' and len(sent)==1

def test_unavailable_or_exhausted_direct_chat_is_not_left_queued(tmp_path):
    service,(owner,_),_,sent,budget=setup_assistant(tmp_path,limit=1)
    chat=service.create(owner,[])
    with budget.request('f'*32):pass
    with pytest.raises(AssistantError) as exc:service.begin_direct(owner,chat['id'],uuid.uuid4().hex,'Hello')
    assert exc.value.code=='daily_limit_reached'
    assert service.get(owner,chat['id'])['turns']==[] and not sent

def test_direct_failure_preserves_specific_safe_reason(tmp_path):
    import urllib.error
    def fail(_):raise urllib.error.HTTPError('https://api.deepseek.com/chat/completions',429,'synthetic limit',None,None)
    service,(owner,_),_,_,_=setup_assistant(tmp_path,transport=fail)
    chat=service.create(owner,[])
    turn=service.begin_direct(owner,chat['id'],uuid.uuid4().hex,'Hello')
    service.run_direct(owner,chat['id'],turn['id'],lambda _:None)
    saved=service.get(owner,chat['id'])['turns'][0]
    assert saved['status']=='failed' and saved['reason']=='model_rate_limited'

def test_duplicate_live_request_does_not_dispatch_twice(tmp_path):
    service,(owner,_),_,sent,budget=setup_assistant(tmp_path,transport=lambda _:b'Hello')
    chat=service.create(owner,[]);request=uuid.uuid4().hex
    first=service.begin_direct(owner,chat['id'],request,'Hello')
    service.run_direct(owner,chat['id'],first['id'],lambda _:None)
    duplicate=service.begin_direct(owner,chat['id'],request,'Hello')
    service.run_direct(owner,chat['id'],duplicate['id'],lambda _:None)
    assert len(sent)==1 and budget.stats()['used']==1

def test_live_http_is_authenticated_private_and_never_queued(public_data,tmp_path):
    from app.main import create_app
    from conftest import ASGIClient,SCHEMA_PATH
    from test_accounts import register,headers
    public_data.add()
    app=create_app(catalog_path=public_data.catalog_path,data_root=public_data.data_root,schema_path=SCHEMA_PATH,
        accounts_db_path=tmp_path/'accounts.sqlite3',auth_origin='http://127.0.0.1:3104')
    service=app.state.assistant_service
    service.generator.generator._key='synthetic-key'
    service.generator.text_transport=lambda request:iter(['你','好'])
    api=ASGIClient(app);_,cookie=register(app,api,'live-user');_,other=register(app,api,'other-user')
    chat=api.post('/api/v1/assistant/conversations',headers=headers(cookie),json={'notice_ids':[]}).json()
    url='/api/v1/assistant/conversations/'+chat['id']+'/stream'
    body={'request_id':uuid.uuid4().hex,'text':'您好','expected_revision':chat['revision']}
    assert api.post(url,headers=headers(other),json=body).status_code==404
    response=api.post(url,headers=headers(cookie),json=body)
    assert response.status_code==200 and response.headers['content-type'].startswith('text/event-stream')
    events=[json.loads(line[6:]) for line in response.text.splitlines() if line.startswith('data: ')]
    assert events[0]['turn']['status']=='running'
    assert [event['text'] for event in events if event['type']=='delta']==['你','好']
    assert events[-1]['type']=='done' and events[-1]['turn']['status']=='finished'
    assert app.state.model_budget.stats()['used']==1

def test_provider_text_stream_accepts_plain_deltas_and_rejects_truncation(monkeypatch):
    from app.assistant.streaming import stream_text
    from app.importing.activity import ActivityFailure
    class Response:
        def __init__(self,lines):self.lines=iter(lines)
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def readline(self,n):return next(self.lines,b'')
    class Opener:
        lines=[]
        def open(self,*args,**kwargs):return Response(self.lines)
    opener=Opener()
    monkeypatch.setattr('urllib.request.build_opener',lambda *args:opener)
    def event(delta,reason=None):return ('data: '+json.dumps({'choices':[{'delta':delta,'finish_reason':reason}]})+'\n').encode()
    opener.lines=[event({'content':'Hi'}),event({},'stop'),b'data: [DONE]\n']
    assert list(stream_text(object()))==['Hi']
    opener.lines=[event({'content':'partial'}),event({},'length')]
    with pytest.raises(ActivityFailure,match='truncated'):list(stream_text(object()))

def test_cancelling_stream_prevents_more_text_and_a_second_charge(tmp_path):
    service,(owner,_),_,_,budget=setup_assistant(tmp_path)
    service.generator.text_transport=lambda request:iter(['first','second'])
    chat=service.create(owner,[])
    turn=service.begin_direct(owner,chat['id'],uuid.uuid4().hex,'Hello')
    received=[]
    def receive(chunk):
        received.append(chunk);service.cancel(owner,chat['id'])
    service.run_direct(owner,chat['id'],turn['id'],receive)
    assert received==['first']
    assert service.get(owner,chat['id'])['turns'][0]['status']=='interrupted'
    assert service.get(owner,chat['id'])['turns'][0]['answer']['paragraphs'][0]['text']=='first'
    assert budget.stats()['used']==1

def test_closing_duplicate_connection_does_not_cancel_original_reply(tmp_path):
    import asyncio,threading
    from app.assistant.live import live_response
    service,(owner,_),_,_,_=setup_assistant(tmp_path)
    started=threading.Event();release=threading.Event()
    def chunks(request):
        yield 'first';started.set();release.wait(5);yield 'second'
    service.generator.text_transport=chunks
    chat=service.create(owner,[]);token=uuid.uuid4().hex
    turn=service.begin_direct(owner,chat['id'],token,'Hello')
    worker=threading.Thread(target=lambda:service.run_direct(owner,chat['id'],turn['id'],lambda _:None));worker.start()
    assert started.wait(3)
    duplicate=service.begin_direct(owner,chat['id'],token,'Hello')
    class Request:
        async def is_disconnected(self):return False
    async def close():
        response=live_response(service,owner,chat['id'],duplicate,Request())
        await anext(response.body_iterator)
        await response.body_iterator.aclose()
    try:
        asyncio.run(close())
        assert service.get(owner,chat['id'])['turns'][0]['status']=='running'
    finally:release.set();worker.join(5)

def test_long_plain_code_reply_is_not_split_inside_a_fence(tmp_path):
    text='```python\n'+('print(1)\n'*300)+'```'
    service,(owner,_),_,_,_=setup_assistant(tmp_path,transport=lambda _:text.encode())
    chat=service.create(owner,[]);turn=service.begin_direct(owner,chat['id'],uuid.uuid4().hex,'Show code')
    service.run_direct(owner,chat['id'],turn['id'],lambda _:None)
    paragraphs=service.get(owner,chat['id'])['turns'][0]['answer']['paragraphs']
    assert len(paragraphs)==1 and paragraphs[0]['text']==text

def test_new_stream_closed_before_worker_is_not_left_running(tmp_path):
    import asyncio
    from app.assistant.live import live_response
    service,(owner,_),_,sent,budget=setup_assistant(tmp_path)
    chat=service.create(owner,[]);turn=service.begin_direct(owner,chat['id'],uuid.uuid4().hex,'Hello')
    class Request:
        async def is_disconnected(self):return False
    async def close():
        response=live_response(service,owner,chat['id'],turn,Request())
        await anext(response.body_iterator);await response.body_iterator.aclose()
    asyncio.run(close())
    assert service.get(owner,chat['id'])['turns'][0]['status']=='interrupted'
    assert not sent and budget.stats()['used']==0

def test_recovery_keeps_old_waiting_question_without_leaving_a_queue(tmp_path):
    service,(owner,_),_,sent,budget=setup_assistant(tmp_path)
    chat=service.create(owner,[])
    service.send(owner,chat['id'],uuid.uuid4().hex,'Old waiting question')
    service.recover()
    turn=service.get(owner,chat['id'])['turns'][0]
    assert turn['status']=='interrupted' and turn['reason']=='legacy_queue_cancelled'
    assert turn['text']=='Old waiting question' and not sent and budget.stats()['used']==0
