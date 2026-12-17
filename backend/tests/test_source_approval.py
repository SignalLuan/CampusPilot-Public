import pytest

from app.accounts.service import AccountError
from app.subscriptions.service import SubscriptionService
from app.subscriptions.probe import SourceProbe
from app.importing.browser import BrowserCapture
from test_accounts import setup, register, headers


NAME='合成志愿协会'
URL='https://mp.weixin.qq.com/s/synthetic-approval'
HTML=f'<html><h1>志愿者招募通知</h1><a id="js_name">{NAME}</a><span id="publish_time">2026-11-28</span><div id="js_content"><p>面向学生招募图书馆志愿者，欢迎报名参与志愿服务。</p></div></html>'


class Reader:
    def read(self,url,budget):
        return BrowserCapture(url,HTML.encode(),'text/html',title='志愿者招募通知')


def candidate(app,owner):
    service=app.state.subscription_service
    item=service.submit(owner,NAME,URL,'合成测试')['requests'][0]
    app.state.source_verifier.probe=SourceProbe(service.catalog,browser_reader=Reader())
    assert app.state.source_verifier.run_once()
    return service.requests(owner)['requests'][0]


def test_admin_approves_new_readable_source_persistently_but_owner_still_confirms(public_data,tmp_path):
    app,api=setup(public_data,tmp_path)
    member,member_cookie=register(app,api,'student')
    admin,admin_cookie=register(app,api,'reviewer')
    with app.state.account_service.connect() as db:
        db.execute("UPDATE users SET role='admin' WHERE id=?",(admin.json()['user']['id'],))
    owner=member.json()['user']['id'];item=candidate(app,owner)
    assert item['registration_ready'] is True
    path='/api/v1/admin/source-requests/approve'
    assert api.post(path,json={'request_id':item['id']},headers=headers(member_cookie)).status_code==403
    response=api.post(path,json={'request_id':item['id']},headers=headers(admin_cookie))
    assert response.status_code==200,response.text
    item=response.json()['requests'][0]
    assert item['status']=='awaiting_confirmation' and item['candidate']['name']==NAME
    assert item['collection_state']=='queued'
    source_id=item['candidate']['id']
    assert app.state.subscription_service.follows(owner)['source_ids']==[]
    assert source_id in SubscriptionService(app.state.account_service).catalog
    again=api.post(path,json={'request_id':item['id']},headers=headers(admin_cookie))
    assert again.status_code==200
    assert len([s for s in app.state.subscription_service.sources()['sources'] if s['name']==NAME])==1
    confirmed=api.post('/api/v1/me/source-requests/confirm',json={'request_id':item['id'],'source_id':source_id},headers=headers(member_cookie))
    assert confirmed.status_code==200
    assert app.state.subscription_service.follows(owner)['source_ids']==[source_id]


def test_unread_or_invalidated_candidate_cannot_be_approved(tmp_path):
    from test_source_verification import prepared
    service,verifier,owner=prepared(tmp_path,lambda r:{'state':'needs_link','message':'补充链接','evidence':[]})
    with service.accounts.connect() as db:db.execute("UPDATE users SET role='admin' WHERE id=?",(owner,))
    item=service.submit(owner,'未知来源','','')['requests'][0]
    verifier.run_once()
    with pytest.raises(AccountError) as denied:service.approve(item['id'],owner)
    assert denied.value.status==409


def test_recheck_invalidates_a_previously_readable_candidate(public_data,tmp_path):
    app,api=setup(public_data,tmp_path)
    member,cookie=register(app,api,'reviewer')
    owner=member.json()['user']['id']
    with app.state.account_service.connect() as db:db.execute("UPDATE users SET role='admin' WHERE id=?",(owner,))
    item=candidate(app,owner)
    assert item['registration_ready']
    app.state.source_verifier.enqueue(owner,item['id'],force=True)
    assert not app.state.subscription_service.requests(owner)['requests'][0]['registration_ready']
    assert api.post('/api/v1/admin/source-requests/approve',json={'request_id':item['id']},headers=headers(cookie)).status_code==409


def test_readable_name_mismatch_is_not_approvable(public_data,tmp_path):
    app,api=setup(public_data,tmp_path)
    member,cookie=register(app,api,'reviewer')
    owner=member.json()['user']['id']
    with app.state.account_service.connect() as db:db.execute("UPDATE users SET role='admin' WHERE id=?",(owner,))
    service=app.state.subscription_service;verifier=app.state.source_verifier
    verifier.probe=SourceProbe(service.catalog,browser_reader=Reader())
    item=service.submit(owner,'名称不一致',URL,'')['requests'][0]
    verifier.run_once()
    assert not service.requests(owner)['requests'][0]['registration_ready']
    assert api.post('/api/v1/admin/source-requests/approve',json={'request_id':item['id']},headers=headers(cookie)).status_code==409


def test_approved_source_is_collected_and_visible_through_shared_bridge(public_data,tmp_path):
    app,api=setup(public_data,tmp_path)
    member,cookie=register(app,api,'student')
    owner=member.json()['user']['id']
    with app.state.account_service.connect() as db:db.execute("UPDATE users SET role='admin' WHERE id=?",(owner,))
    item=candidate(app,owner)
    item=app.state.subscription_service.approve(item['id'],owner)['requests'][0]
    source_id=item['source_id']
    app.state.subscription_service.confirm(owner,item['id'],source_id)
    current_day=app.state.subscription_service._day_start()[:10]
    app.state.registered_collector.fetcher=lambda url,source:HTML.replace('2026-11-28',current_day)
    app.state.registered_collector.discovery=lambda source:{'urls':[URL],'state':'checked'}
    from app.collection.store import CollectionStore
    store=CollectionStore(app.state.registered_collector.database)
    store.set_meta('live_enabled',True);store.set_meta('heartbeat','original-heartbeat')
    assert app.state.registered_collector.run_once()
    assert store.live_enabled() is True
    assert store.state()['heartbeat']=='original-heartbeat'
    listing=api.get('/api/v1/updates').json()
    assert len(listing['items'])==1,listing
    notice=listing['items'][0]
    detail=api.get('/api/v1/updates/'+notice['id']).json()
    assert NAME==detail['publisher'] and '图书馆志愿者' in detail['source_text']
    assert detail['report'] is None and app.state.report_coordinator.pending==set()
    assert detail['processing_reason']=='source_text_only'
    assert app.state.subscription_service.requests(owner)['requests'][0]['collection_state']=='collected'
    api.post('/api/v1/me/source-requests/confirm',json={'request_id':item['id'],'source_id':source_id},headers=headers(cookie))
    docs=app.state.account_personal_service.documents_for(owner)
    assert any(source_id in doc['source_ids'] and '图书馆志愿者' in doc['text'] for doc in docs)
    # No repeated fetching when the source is not due.
    app.state.registered_collector.fetcher=lambda *a:pytest.fail('not due')
    assert not app.state.registered_collector.run_once()

    from app.main import create_app
    from conftest import ASGIClient,SCHEMA_PATH
    class Feed:
        def listing(self):return {'items':[],'total':0,'state':{'heartbeat':'original-feed'}}
        def documents(self):return []
        def detail(self,item_id):pytest.fail('local notice must have a local detail')
    bridged=create_app(catalog_path=public_data.catalog_path,data_root=public_data.data_root,schema_path=SCHEMA_PATH,
        accounts_db_path=tmp_path/'accounts.sqlite3',auth_origin='http://127.0.0.1:3104',public_feed=Feed())
    client=ASGIClient(bridged)
    result=client.get('/api/v1/updates').json()
    assert result['state']['heartbeat']=='original-feed' and result['total']==1
    assert client.get('/api/v1/updates/'+notice['id']).json()['publisher']==NAME
    assert any(source_id in d.get('source_ids',[]) for d in bridged.state.account_personal_service.documents_for(owner))


def test_bridge_adds_only_registered_source_candidate_counts(public_data,tmp_path):
    from app.main import create_app
    from app.collection.store import CollectionStore
    from app.collection.config import SOURCES
    from conftest import ASGIClient,SCHEMA_PATH
    from datetime import datetime,timezone
    app,api=setup(public_data,tmp_path)
    user,cookie=register(app,api,'reviewer');owner=user.json()['user']['id']
    with app.state.account_service.connect() as db:db.execute("UPDATE users SET role='admin' WHERE id=?",(owner,))
    item=candidate(app,owner);app.state.subscription_service.approve(item['id'],owner)
    source=app.state.subscription_service.registered_sources()[0]
    store=CollectionStore(app.state.registered_collector.database);now=datetime.now(timezone.utc)
    store.discover(source,['https://mp.weixin.qq.com/s/unread-one','https://mp.weixin.qq.com/s/failed-one'],now)
    store.candidate_done('https://mp.weixin.qq.com/s/failed-one',now,'wechat_verification_required',source_id=source.id)
    store.discover(SOURCES[0],['https://mp.weixin.qq.com/s/original-unread'],now)
    class Feed:
        def listing(self):return {'items':[],'total':0,'state':{'heartbeat':'upstream','unread_candidates':5,'failed_candidates':2}}
    bridged=create_app(catalog_path=public_data.catalog_path,data_root=public_data.data_root,schema_path=SCHEMA_PATH,
        accounts_db_path=tmp_path/'accounts.sqlite3',auth_origin='http://127.0.0.1:3104',public_feed=Feed())
    state=ASGIClient(bridged).get('/api/v1/updates').json()['state']
    assert state['heartbeat']=='upstream'
    assert state['unread_candidates']==6 and state['failed_candidates']==3
