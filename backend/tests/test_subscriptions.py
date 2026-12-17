from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from conftest import ASGIClient
from test_accounts import setup, headers, register
from test_personal_matching import profile


def test_following_is_private_and_validated(public_data,tmp_path):
    app,api=setup(public_data,tmp_path);a,ca=register(app,api,'student-a');b,cb=register(app,api,'student-b')
    listing=api.get('/api/v1/sources',headers=headers(ca))
    assert listing.status_code==200
    assert len(listing.json()['sources'])==12
    source=listing.json()['sources'][0]['id']
    assert api.get('/api/v1/me/follows',headers=headers()).status_code==401
    empty=api.get('/api/v1/me/follows',headers=headers(ca)).json()
    assert empty['source_ids']==[]
    assert api.get('/api/v1/personal',headers=headers(ca)).json()['followed_sources_count']==0
    changed=api.request('PUT','/api/v1/me/follows',json={'source_ids':[source]},headers=headers(ca)).json()
    assert changed['source_ids']==[source]
    assert api.get('/api/v1/personal',headers=headers(ca)).json()['followed_sources_count']==1
    assert changed['version']!=empty['version']
    repeated=api.request('PUT','/api/v1/me/follows',json={'source_ids':[source,source]},headers=headers(ca)).json()
    assert repeated==changed
    assert api.get('/api/v1/me/follows',headers=headers(cb)).json()['source_ids']==[]


def test_unfollow_waits_for_old_scan_and_keeps_existing_readable_public_matches(public_data,tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    import threading
    app,api=setup(public_data,tmp_path);a,ca=register(app,api,'student-a')
    owner=a.json()['user']['id'];manager=app.state.account_personal_service;subscriptions=app.state.subscription_service
    source='college-sysu-sges'
    doc={'key':'public','title':'机器人科研','text':'机器人研究','url':'https://sges.sysu.edu.cn/article/1','href':'/updates/public','source_ids':[source]}
    manager.documents=lambda:[doc]
    api.request('PUT','/api/v1/personal',json=profile(interests='机器人'),headers=headers(ca))
    api.request('PUT','/api/v1/me/follows',json={'source_ids':[source]},headers=headers(ca))
    selected=manager.for_user(owner);entered=threading.Event();release=threading.Event();changing=threading.Event()
    original=selected.documents
    def captured():
        documents=original()
        if not entered.is_set():
            entered.set();assert release.wait(5)
        return documents
    selected.documents=captured
    def change():
        changing.set()
        return manager.apply_change(owner,lambda:subscriptions.replace_follows(owner,[]))
    with ThreadPoolExecutor(max_workers=2) as pool:
        scanning=pool.submit(selected.scan);assert entered.wait(2)
        changed=pool.submit(change);assert changing.wait(2)
        release.set();scanning.result(timeout=5);changed.result(timeout=5)
    assert len(selected.get()['matches'])==1
    assert selected.get()['matches'][0]['status']=='related'
    selected.scan()
    assert len(selected.get()['matches'])==1
    assert api.request('PUT','/api/v1/me/follows',json={'source_ids':['unknown']},headers=headers(ca)).status_code==422
    assert api.request('PUT','/api/v1/me/follows',json={'source_ids':[]},headers=headers(ca)).json()['source_ids']==[]
    assert api.request('PUT','/api/v1/me/follows',json={'source_ids':[source]},headers=headers(ca,'https://attacker.invalid')).status_code==403


def test_source_requests_private_idempotent_and_cannot_fetch_arbitrary_urls(public_data,tmp_path):
    app,api=setup(public_data,tmp_path);a,ca=register(app,api,'student-a');b,cb=register(app,api,'student-b')
    body={'name':'新学院公众号','url':'https://college.example.edu.cn/notices','note':'只关注学生招募'}
    created=api.post('/api/v1/me/source-requests',json=body,headers=headers(ca))
    assert created.status_code==201
    first=created.json()['requests'][0]
    assert first['status']=='pending' and first['candidate'] is None
    assert api.post('/api/v1/me/source-requests',json=body,headers=headers(ca)).json()['requests']==[first]
    assert api.get('/api/v1/me/source-requests',headers=headers(cb)).json()['requests']==[]
    assert api.get('/api/v1/admin/source-requests',headers=headers(ca)).status_code==403
    for url in ['http://127.0.0.1/a','https://127.0.0.1/a','https://localhost/a','https://10.0.0.1/a','https://example.test@127.0.0.1/a','file:///private','https://[::1]/','https://169.254.169.254/']:
        assert api.post('/api/v1/me/source-requests',json={**body,'url':url},headers=headers(ca)).status_code==422
    assert api.post('/api/v1/me/source-requests/confirm',json={'request_id':first['id'],'source_id':'college-sysu-sges'},headers=headers(cb)).status_code==404
    assert api.post('/api/v1/me/source-requests/confirm',json={'request_id':first['id'],'source_id':'college-sysu-sges'},headers=headers(ca)).status_code==409


def test_admin_candidate_needs_owner_confirmation_and_cannot_invent_sources(public_data,tmp_path):
    app,api=setup(public_data,tmp_path);a,ca=register(app,api,'student-a');b,cb=register(app,api,'reviewer')
    with app.state.account_service.connect() as db:db.execute("UPDATE users SET role='admin' WHERE id=?",(b.json()['user']['id'],))
    assert api.get('/api/v1/auth/session',headers=headers(cb)).json()['user']['role']=='admin'
    request=api.post('/api/v1/me/source-requests',json={'name':'遥感学院','url':'','note':''},headers=headers(ca)).json()['requests'][0]
    source='college-sysu-sges'
    url='/api/v1/admin/source-requests'
    payload={'request_id':request['id'],'status':'awaiting_confirmation','source_id':'not-verified','message':'候选'}
    assert api.request('PUT',url,json=payload,headers=headers(cb)).status_code==422
    assert api.request('PUT',url,json={**payload,'source_id':source},headers=headers(ca)).status_code==403
    result=api.request('PUT',url,json={**payload,'source_id':source},headers=headers(cb))
    assert result.status_code==200
    assert api.get('/api/v1/me/follows',headers=headers(ca)).json()['source_ids']==[]
    candidate=api.get('/api/v1/me/source-requests',headers=headers(ca)).json()['requests'][0]
    assert candidate['candidate']['id']==source and candidate['status']=='awaiting_confirmation'
    confirmed=api.post('/api/v1/me/source-requests/confirm',json={'request_id':request['id'],'source_id':source},headers=headers(ca))
    assert confirmed.status_code==200 and confirmed.json()['requests'][0]['status']=='connected'
    assert api.get('/api/v1/me/follows',headers=headers(ca)).json()['source_ids']==[source]
    assert api.post('/api/v1/me/source-requests/confirm',json={'request_id':request['id'],'source_id':source},headers=headers(ca)).status_code==200
    assert api.get('/api/v1/me/follows',headers=headers(cb)).json()['source_ids']==[]


def test_follow_change_keeps_readable_public_matches_for_both_owners(public_data,tmp_path):
    app,api=setup(public_data,tmp_path);a,ca=register(app,api,'student-a');b,cb=register(app,api,'student-b')
    source='college-sysu-sges'
    docs=[{'key':'collected:public','published_date':datetime.fromtimestamp(app.state.account_service.clock(),ZoneInfo('Asia/Shanghai')).date().isoformat(),'title':'机器人科研招募','text':'机器人研究','url':'https://sges.sysu.edu.cn/article/123','href':'/updates/public','source_ids':[source]}]
    app.state.account_personal_service.documents=lambda:docs
    for cookie in [ca,cb]:
        assert api.request('PUT','/api/v1/personal',json=profile(interests='机器人'),headers=headers(cookie)).status_code==200
        assert api.get('/api/v1/personal',headers=headers(cookie)).json()['matches'][0]['status']=='related'
    assert api.request('PUT','/api/v1/me/follows',json={'source_ids':[source]},headers=headers(ca)).status_code==200
    assert api.get('/api/v1/personal',headers=headers(ca)).json()['matches'][0]['status']=='related'
    assert api.get('/api/v1/personal',headers=headers(cb)).json()['matches'][0]['status']=='related'
    assert api.request('PUT','/api/v1/me/follows',json={'source_ids':[]},headers=headers(ca)).status_code==200
    app.state.account_personal_service.scan()
    assert api.get('/api/v1/personal',headers=headers(ca)).json()['matches'][0]['status']=='related'


def test_follow_change_preserves_last_public_matches_when_feed_is_offline(public_data,tmp_path):
    app,api=setup(public_data,tmp_path);a,ca=register(app,api,'student-a')
    manager=app.state.account_personal_service;source='college-sysu-sges'
    doc={'key':'public','title':'机器人科研','text':'机器人研究','url':'https://sges.sysu.edu.cn/article/1','href':'/updates/public','source_ids':[source]}
    manager.documents=lambda:[doc]
    api.request('PUT','/api/v1/personal',json=profile(interests='机器人'),headers=headers(ca))
    api.request('PUT','/api/v1/me/follows',json={'source_ids':[source]},headers=headers(ca))
    assert len(api.get('/api/v1/personal',headers=headers(ca)).json()['matches'])==1
    def offline():raise OSError('public feed is offline')
    manager.documents=offline
    response=api.request('PUT','/api/v1/me/follows',json={'source_ids':['college-sysu-ise']},headers=headers(ca))
    assert response.status_code==200
    snapshot=api.get('/api/v1/personal',headers=headers(ca)).json()
    assert len(snapshot['matches'])==1
    assert snapshot['error']=='scan_unavailable'


def test_candidate_changed_after_display_requires_new_confirmation(public_data,tmp_path):
    app,api=setup(public_data,tmp_path);a,ca=register(app,api,'student-a');b,cb=register(app,api,'reviewer')
    with app.state.account_service.connect() as db:db.execute("UPDATE users SET role='admin' WHERE id=?",(b.json()['user']['id'],))
    item=api.post('/api/v1/me/source-requests',json={'name':'学院','url':'','note':''},headers=headers(ca)).json()['requests'][0]
    for source in ['college-sysu-sges','college-sysu-ise']:
        api.request('PUT','/api/v1/admin/source-requests',json={'request_id':item['id'],'status':'awaiting_confirmation','source_id':source,'message':'核对候选'},headers=headers(cb))
    response=api.post('/api/v1/me/source-requests/confirm',json={'request_id':item['id'],'source_id':'college-sysu-sges'},headers=headers(ca))
    assert response.status_code==409
    assert api.get('/api/v1/me/follows',headers=headers(ca)).json()['source_ids']==[]


def test_slow_profile_scan_does_not_block_another_request(public_data,tmp_path):
    import asyncio
    import threading
    import httpx
    app,api=setup(public_data,tmp_path);a,ca=register(app,api,'student-a')
    selected=app.state.account_personal_service.for_user(a.json()['user']['id'])
    original=selected.save;entered=threading.Event();release=threading.Event()
    def slow(value):
        entered.set();assert release.wait(3)
        return original(value)
    selected.save=slow
    async def exercise():
        timer=threading.Timer(1,release.set);timer.start()
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://testserver') as client:
                saving=asyncio.create_task(client.put('/api/v1/personal',json=profile(),headers=headers(ca)))
                assert await asyncio.to_thread(entered.wait,2)
                health=await client.get('/api/v1/health')
                unblocked=not release.is_set()
                release.set();saved=await saving
                assert health.status_code==200 and saved.status_code==200
                assert unblocked,'Unrelated request stalled until synchronous profile scan released'
        finally:release.set();timer.cancel()
    asyncio.run(exercise())
