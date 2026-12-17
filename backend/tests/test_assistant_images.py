"""Private pictures use real SQLite, Pillow and API boundaries with synthetic model output."""
import base64
import io
import json
import uuid

import pytest
from PIL import Image, PngImagePlugin

from app.assistant.service import AssistantError, AssistantService
from test_assistant import setup_assistant


def picture(color='red', *, size=(12, 8), format='PNG', metadata=False):
    output=io.BytesIO();image=Image.new('RGB',size,color)
    options={}
    if metadata:
        info=PngImagePlugin.PngInfo();info.add_text('private','PRIVATE_METADATA_SENTINEL');options['pnginfo']=info
    image.save(output,format=format,**options)
    return {'name':'private.png','data_url':f'data:image/{format.lower()};base64,'+base64.b64encode(output.getvalue()).decode()}


def send(service,owner,chat,*,images=None,thinking=False,text='Describe this',request=None,intent='chat'):
    return service.send(owner,chat['id'],request or uuid.uuid4().hex,text,images=images,thinking=thinking,intent=intent)


def test_private_images_normalize_metadata_persist_and_cascade(tmp_path):
    service,(a,b),_,_,_=setup_assistant(tmp_path);chat=service.create(a,[])
    turn=send(service,a,chat,images=[picture(metadata=True)],thinking=True,text='')
    assert turn['text'].strip() and turn['thinking'] is True
    meta=turn['images'][0]
    assert set(meta)=={'id','name','content_type','width','height','byte_size','href'}
    assert meta['href']==f"/api/assistant/conversations/{chat['id']}/images/{meta['id']}"
    assert (meta['width'],meta['height'],meta['content_type'])==(12,8,'image/png')
    assert 'base64' not in json.dumps(service.get(a,chat['id']))
    blob=service.image(a,chat['id'],meta['id'])
    assert b'PRIVATE_METADATA_SENTINEL' not in blob['data']
    assert len(blob['data'])==meta['byte_size']
    other=service.create(a,[])
    for owner,conversation in [(b,chat['id']),(a,other['id'])]:
        with pytest.raises(AssistantError) as error:service.image(owner,conversation,meta['id'])
        assert error.value.status==404
    restarted=AssistantService(service.accounts,service.resolve,service.generator,service.budget)
    assert restarted.image(a,chat['id'],meta['id'])['data']==blob['data']
    assert restarted.get(a,chat['id'])['turns'][0]['thinking'] is True
    restarted.delete(a,chat['id'])
    with pytest.raises(AssistantError):restarted.image(a,chat['id'],meta['id'])
    with service.accounts.connect() as db:assert db.execute('SELECT count(*) FROM assistant_images').fetchone()[0]==0


@pytest.mark.parametrize('images',[
    [{'name':'x','data_url':'https://example.com/private.png'}],
    [{'name':'x','data_url':'data:image/png;base64,bm90IGEgcGljdHVyZQ=='}],
    [picture()]*4,
    [{'name':'x','data_url':'data:image/svg+xml;base64,PHN2Zy8+'}],
    [{'name':'x','data_url':'data:image/png;base64,'+'A'*(6*1024*1024)}],
])
def test_invalid_images_never_queue_or_charge(tmp_path,images):
    service,(a,_),_,sent,budget=setup_assistant(tmp_path);chat=service.create(a,[])
    with pytest.raises(AssistantError):send(service,a,chat,images=images)
    assert service.get(a,chat['id'])['turns']==[] and budget.stats()['used']==0 and not sent


def test_animated_and_oversized_dimensions_refused(tmp_path):
    service,(a,_),_,_,_=setup_assistant(tmp_path);chat=service.create(a,[])
    output=io.BytesIO()
    Image.new('RGB',(2,2),'red').save(output,format='PNG',save_all=True,append_images=[Image.new('RGB',(2,2),'blue')],duration=100,loop=0)
    animated={'name':'x.png','data_url':'data:image/png;base64,'+base64.b64encode(output.getvalue()).decode()}
    for image in (animated,picture(size=(6000,4001))):
        with pytest.raises(AssistantError):send(service,a,chat,images=[image])


def test_idempotency_compares_picture_content_and_thinking(tmp_path):
    service,(a,_),_,_,_=setup_assistant(tmp_path);chat=service.create(a,[]);token=uuid.uuid4().hex
    first=send(service,a,chat,images=[picture()],request=token)
    assert send(service,a,chat,images=[picture()],request=token)['id']==first['id']
    for options in [dict(images=[picture('blue')]),dict(images=[picture()],thinking=True),dict(images=[])]:
        with pytest.raises(AssistantError) as error:send(service,a,chat,request=token,**options)
        assert error.value.code=='request_content_changed' and error.value.status==409


def test_plan_pictures_and_invalid_thinking_reject_before_charge(tmp_path):
    service,(a,_),_,sent,budget=setup_assistant(tmp_path);service.actions=object();chat=service.create(a,['reference:a'])
    with pytest.raises(AssistantError) as error:send(service,a,chat,images=[picture()],intent='plan')
    assert error.value.code=='plan_images_analyze_in_chat_first'
    for value in ('yes',1,None):
        with pytest.raises(AssistantError):send(service,a,chat,thinking=value)
    assert not sent and budget.stats()['used']==0 and service.get(a,chat['id'])['turns']==[]


def test_context_keeps_recent_text_and_six_pictures_including_current(tmp_path):
    service,(a,_),_,_,_=setup_assistant(tmp_path);chat=service.create(a,[]);contexts=[]
    def generate(context,key,*,dispatch):
        contexts.append(context)
        return dispatch(lambda:{'paragraphs':[{'kind':'message','text':'Synthetic answer','citations':[]}]})
    service.generator.generate=generate
    for index in range(4):
        send(service,a,chat,images=[picture('red'),picture('blue'),picture('green')],text=f'Picture batch {index}',thinking=index==3)
        assert service.drain_once()
    context=contexts[-1]
    assert context['thinking'] is True and len(context['images'])==3
    assert sum(len(entry.get('images',[])) for entry in context['history'])==3
    assert [entry['question'].split('\n')[0] for entry in context['history']]==['Picture batch 0','Picture batch 1','Picture batch 2']
    assert sum(entry.get('images_omitted',0) for entry in context['history'])==6
    assert all('省略' in entry['question'] for entry in context['history'][:2])
    assert all(image['data_url'].startswith('data:image/png;base64,') for image in context['images'])


@pytest.mark.parametrize('scope',['ACCOUNT_STORAGE_BYTES','GLOBAL_STORAGE_BYTES'])
def test_storage_capacity_is_atomic_and_does_not_create_turn(tmp_path,monkeypatch,scope):
    from app.assistant import images as image_store
    service,(a,_),_,_,budget=setup_assistant(tmp_path);chat=service.create(a,[])
    monkeypatch.setattr(image_store,scope,1)
    with pytest.raises(AssistantError) as error:send(service,a,chat,images=[picture()])
    assert error.value.status==413 and 'storage' in error.value.code
    assert service.get(a,chat['id'])['turns']==[] and budget.stats()['used']==0


def test_legacy_text_dto_has_empty_images_and_thinking_off(tmp_path):
    service,(a,_),_,_,_=setup_assistant(tmp_path);chat=service.create(a,[])
    turn=service.send(a,chat['id'],uuid.uuid4().hex,'Hello')
    assert turn['images']==[] and turn['thinking'] is False


def test_image_name_limit_matches_client_200_codepoints(tmp_path):
    service,(a,_),_,_,_=setup_assistant(tmp_path);chat=service.create(a,[])
    image={**picture(),'name':'图'*201}
    with pytest.raises(AssistantError):send(service,a,chat,images=[image])


@pytest.mark.parametrize('format,mime',[('JPEG','image/jpeg'),('WEBP','image/webp')])
def test_jpeg_and_webp_are_reencoded_with_the_verified_type(tmp_path,format,mime):
    service,(a,_),_,_,_=setup_assistant(tmp_path);chat=service.create(a,[])
    turn=send(service,a,chat,images=[picture(format=format)])
    meta=turn['images'][0];blob=service.image(a,chat['id'],meta['id'])
    assert meta['content_type']==mime and blob['content_type']==mime
    with Image.open(io.BytesIO(blob['data'])) as image:
        assert image.format==format and image.size==(12,8)


def test_normalized_size_is_bounded_after_decoding(tmp_path,monkeypatch):
    import random
    from app.assistant import images as image_store
    randomizer=random.Random(42)
    output=io.BytesIO();Image.frombytes('RGB',(256,256),randomizer.randbytes(256*256*3)).save(output,format='JPEG',quality=5)
    image={'name':'noise.jpg','data_url':'data:image/jpeg;base64,'+base64.b64encode(output.getvalue()).decode()}
    assert len(output.getvalue())<10000
    monkeypatch.setattr(image_store,'IMAGE_BYTES',10000)
    service,(a,_),_,_,_=setup_assistant(tmp_path);chat=service.create(a,[])
    with pytest.raises(AssistantError) as error:send(service,a,chat,images=[image])
    assert error.value.code=='normalized_image_too_large' and service.get(a,chat['id'])['turns']==[]


def test_storage_account_scope_and_delete_reclaims_capacity(tmp_path,monkeypatch):
    from app.assistant import images as image_store
    service,(a,b),_,_,_=setup_assistant(tmp_path);chat=service.create(a,[])
    turn=send(service,a,chat,images=[picture()]);size=turn['images'][0]['byte_size']
    service.cancel(a,chat['id'])
    monkeypatch.setattr(image_store,'ACCOUNT_STORAGE_BYTES',size)
    other_a=service.create(a,[]);other_b=service.create(b,[])
    with pytest.raises(AssistantError) as error:send(service,a,other_a,images=[picture()])
    assert error.value.code=='account_image_storage_limit'
    assert send(service,b,other_b,images=[picture()])['images']
    service.delete(a,chat['id'])
    assert send(service,a,other_a,images=[picture()])['images']


def test_global_storage_limit_serializes_concurrent_accounts(tmp_path,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from app.assistant import images as image_store
    service,(a,b),_,_,_=setup_assistant(tmp_path);one=service.create(a,[]);two=service.create(b,[])
    normalized,_=image_store.normalize([picture()]);monkeypatch.setattr(image_store,'GLOBAL_STORAGE_BYTES',normalized[0]['byte_size'])
    def submit(owner,chat):
        try:return send(service,owner,chat,images=[picture()])
        except AssistantError as error:return error.code
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures=[pool.submit(submit,a,one),pool.submit(submit,b,two)]
        results=[future.result() for future in futures]
    assert sum(isinstance(result,dict) for result in results)==1 and 'global_image_storage_limit' in results
    with service.accounts.connect() as db:
        assert db.execute('SELECT count(*) FROM assistant_turns').fetchone()[0]==1
        assert db.execute('SELECT count(*) FROM assistant_images').fetchone()[0]==1


def capture_contexts(service):
    contexts=[]
    def generate(context,key,*,dispatch):
        contexts.append(context)
        return dispatch(lambda:{'paragraphs':[{'kind':'message','text':'Synthetic answer','citations':[]}]})
    service.generator.generate=generate
    return contexts


def image_loads(monkeypatch):
    from app.assistant import images as image_store
    original=image_store.context;loads=[]
    def load(db,turn_id,**kwargs):
        images=original(db,turn_id,**kwargs);loads.append((turn_id,len(images)))
        return images
    monkeypatch.setattr(image_store,'context',load)
    return loads


def test_history_only_loads_picture_blobs_inside_the_six_image_budget(tmp_path,monkeypatch):
    service,(a,_),_,_,_=setup_assistant(tmp_path);chat=service.create(a,[]);contexts=capture_contexts(service)
    turns=[]
    for index in range(3):
        turns.append(send(service,a,chat,images=[picture()]*3,text=f'Batch {index}'))
        assert service.drain_once()
    loads=image_loads(monkeypatch)
    current=send(service,a,chat,images=[picture()]*2);assert service.drain_once()
    assert sum(count for _,count in loads)==6
    assert turns[0]['id'] not in {turn for turn,_ in loads}
    assert set(turn for turn,_ in loads)=={current['id'],turns[-1]['id'],turns[-2]['id']}
    assert [len(entry['images']) for entry in contexts[-1]['history']]==[0,1,3]


def test_revoked_profile_history_never_loads_private_picture_blobs(tmp_path,monkeypatch):
    service,(a,_),_,_,_=setup_assistant(tmp_path,profiles=lambda _:dict(version='v1',profile={'goals':'Private synthetic direction'}))
    chat=service.create(a,[]);contexts=capture_contexts(service)
    service.update(a,chat['id'],{'use_profile':True})
    private=send(service,a,chat,images=[picture()]);assert service.drain_once()
    service.update(a,chat['id'],{'use_profile':False})
    loads=image_loads(monkeypatch)
    send(service,a,chat);assert service.drain_once()
    assert contexts[-1]['history']==[] and private['id'] not in {turn for turn,_ in loads}


def test_plan_history_marks_pictures_omitted_without_loading_blobs(tmp_path,monkeypatch):
    service,(a,_),_,_,_=setup_assistant(tmp_path);chat=service.create(a,['reference:a']);contexts=capture_contexts(service)
    send(service,a,chat,images=[picture()]);assert service.drain_once()
    service.actions=object()
    def plan(context,key,tool,*,dispatch):
        contexts.append(context)
        return dispatch(lambda:{'paragraphs':[{'kind':'advice','text':'Synthetic plan','citations':[]}]},key)
    service.generator.generate_plan=plan
    loads=image_loads(monkeypatch)
    send(service,a,chat,intent='plan');assert service.drain_once()
    context=contexts[-1]
    assert context['images']==[] and context['history'][0]['images']==[]
    assert context['history'][0]['images_omitted']==1 and '省略' in context['history'][0]['question']
    assert loads==[]


def api_fixture(tmp_path):
    from fastapi import FastAPI
    from app.accounts.service import digest
    from app.assistant.routes import assistant_router
    from conftest import ASGIClient
    service,owners,_,_,_=setup_assistant(tmp_path)
    with service.accounts.connect() as db:
        for owner,token in zip(owners,['a'*43,'b'*43]):
            db.execute('INSERT INTO sessions VALUES(?,?,?,?)',(digest(token),owner,service.accounts.clock()+3600,service.accounts.clock()))
    app=FastAPI();app.include_router(assistant_router(service,service.accounts,'http://localhost:3104'))
    return service,owners,ASGIClient(app)


def api_headers(token='a'*43):
    return {'origin':'http://localhost:3104','cookie':'campuspilot_session='+token,'content-type':'application/json'}


def test_image_api_private_bytes_and_message_contract(tmp_path):
    service,(a,b),api=api_fixture(tmp_path);chat=service.create(a,[])
    value=dict(text='',request_id=uuid.uuid4().hex,expected_revision=1,images=[picture(metadata=True)],thinking=True)
    result=api.post(f"/api/v1/assistant/conversations/{chat['id']}/messages",content=json.dumps(value)+' '*17000,headers=api_headers())
    assert result.status_code==202,result.text
    metadata=result.json()['images'][0];path=metadata['href'].replace('/api/assistant/','/api/v1/assistant/')
    fetched=api.get(path,headers=api_headers())
    assert fetched.status_code==200 and fetched.headers['content-type']=='image/png'
    assert 'private' in fetched.headers['cache-control'] and 'no-store' in fetched.headers['cache-control']
    assert fetched.headers['x-content-type-options']=='nosniff' and fetched.headers['content-disposition']=='inline'
    assert b'PRIVATE_METADATA_SENTINEL' not in fetched.content
    assert api.get(path,headers=api_headers('b'*43)).status_code==404
    assert api.get(path,headers={'origin':'http://localhost:3104'}).status_code==401
    assert api.get(path,headers={**api_headers(),'origin':'http://evil.invalid'}).status_code==403
    other=service.create(a,[])
    assert api.get(path.replace(chat['id'],other['id']),headers=api_headers()).status_code==404
    assert b'data:image' not in api.get(f"/api/v1/assistant/conversations/{chat['id']}",headers=api_headers()).content


def test_api_large_body_limit_only_applies_to_messages_and_stream(tmp_path):
    service,(a,_),api=api_fixture(tmp_path);chat=service.create(a,[])
    root=f"/api/v1/assistant/conversations/{chat['id']}"
    for endpoint in ('messages','stream'):
        value=dict(text='Hi',request_id=uuid.uuid4().hex,expected_revision=1)
        huge=json.dumps(value)+' '*(18*1024*1024)
        response=api.post(root+'/'+endpoint,content=huge,headers=api_headers())
        assert response.status_code==413
    assert api.post('/api/v1/assistant/conversations',content='{"notice_ids":[]}'+' '*17000,headers=api_headers()).status_code==413
    assert api.request('PATCH',root,content='{"title":"Valid title"}'+' '*17000,headers=api_headers()).status_code==413
    assert service.get(a,chat['id'])['turns']==[]
