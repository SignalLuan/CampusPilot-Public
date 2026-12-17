import json
import sqlite3

from app.subscriptions.service import SubscriptionService
from test_accounts import setup, headers, register


def directory(api,cookie):
    result=api.get('/api/v1/me/sources',headers=headers(cookie))
    assert result.status_code==200,result.text
    return {item['id'] for item in result.json()['sources']}


def remove(api,cookie,source,**kwargs):
    return api.request('DELETE','/api/v1/me/sources',json={'source_id':source},headers=headers(cookie,**kwargs))


def test_personal_remove_persists_and_only_unfollows_its_owner(public_data,tmp_path):
    app,api=setup(public_data,tmp_path)
    a,ca=register(app,api,'remove-a');b,cb=register(app,api,'remove-b')
    owner=a.json()['user']['id'];other=b.json()['user']['id']
    original=directory(api,ca);source,keep=sorted(original)[:2]
    for cookie in [ca,cb]:
        assert api.request('PUT','/api/v1/me/follows',json={'source_ids':[source,keep]},headers=headers(cookie)).status_code==200
    first_start=app.state.subscription_service.collection_start(source)
    assert remove(api,ca,source).status_code==200
    assert directory(api,ca)==original-{source}
    assert directory(api,cb)==original
    assert api.get('/api/v1/me/follows',headers=headers(ca)).json()['source_ids']==[keep]
    assert set(api.get('/api/v1/me/follows',headers=headers(cb)).json()['source_ids'])=={source,keep}
    assert {s['id'] for s in api.get('/api/v1/sources').json()['sources']}==original
    fresh=SubscriptionService(app.state.account_service)
    assert {s['id'] for s in fresh.sources(owner)['sources']}==original-{source}
    assert {s['id'] for s in fresh.sources(other)['sources']}==original
    assert fresh.collection_start(source)==first_start
    assert remove(api,ca,source).status_code==200
    assert directory(api,ca)==original-{source}


def test_unfollowed_source_can_be_removed_and_explicit_follow_restores_it(public_data,tmp_path):
    app,api=setup(public_data,tmp_path);_,cookie=register(app,api,'remove-idle')
    source=sorted(directory(api,cookie))[0]
    assert remove(api,cookie,source).status_code==200
    assert api.get('/api/v1/me/follows',headers=headers(cookie)).json()['source_ids']==[]
    assert api.request('PUT','/api/v1/me/follows',json={'source_ids':[source]},headers=headers(cookie)).status_code==200
    assert source in directory(api,cookie)


def test_removed_connected_account_can_be_explicitly_reconnected(public_data,tmp_path):
    app,api=setup(public_data,tmp_path);a,cookie=register(app,api,'reconnect-a');_,other=register(app,api,'reconnect-b')
    owner=a.json()['user']['id'];source='wx-removal-demo';request_id='a'*32
    with app.state.account_service.connect() as db:
        db.execute('INSERT INTO registered_sources VALUES(?,?,?,?,?,?)',(source,'合成公众号','https://mp.weixin.qq.com/s/demo',json.dumps(['https://mp.weixin.qq.com/s/demo']),owner,'2026-12-04T00:00:00Z'))
        db.execute('INSERT INTO source_requests VALUES(?,?,?,?,?,?,?,?,?,?)',(request_id,owner,'demo','合成公众号','https://mp.weixin.qq.com/s/demo','','connected',source,'已接入','2026-12-04T00:00:00Z'))
    assert remove(api,cookie,source).status_code==200
    assert source not in directory(api,cookie)
    assert api.post('/api/v1/me/source-requests/connect',json={'request_id':request_id},headers=headers(other)).status_code==404
    assert api.post('/api/v1/me/source-requests/connect',json={'request_id':request_id},headers=headers(cookie)).status_code==200
    assert source in directory(api,cookie)
    assert api.get('/api/v1/me/follows',headers=headers(cookie)).json()['source_ids']==[source]


def test_removal_requires_own_session_trusted_origin_and_exact_body(public_data,tmp_path):
    app,api=setup(public_data,tmp_path);a,cookie=register(app,api,'remove-auth')
    source=sorted(directory(api,cookie))[0]
    assert api.get('/api/v1/me/sources',headers=headers()).status_code==401
    assert remove(api,None,source).status_code==401
    assert remove(api,cookie,source,origin='https://evil.test').status_code==403
    assert remove(api,cookie,'missing-source').status_code==404
    for body in [{'source_id':[]},{'source_id':source,'user_id':a.json()['user']['id']},{}]:
        assert api.request('DELETE','/api/v1/me/sources',json=body,headers=headers(cookie)).status_code==422
    assert source in directory(api,cookie)


def test_removal_rolls_back_if_unfollow_transaction_fails(public_data,tmp_path,monkeypatch):
    app,api=setup(public_data,tmp_path);_,cookie=register(app,api,'remove-rollback')
    source=sorted(directory(api,cookie))[0]
    assert api.request('PUT','/api/v1/me/follows',json={'source_ids':[source]},headers=headers(cookie)).status_code==200
    def fail(*args):raise sqlite3.OperationalError('synthetic transaction failure')
    monkeypatch.setattr(app.state.subscription_service,'_replace',fail)
    assert remove(api,cookie,source).status_code==503
    assert source in directory(api,cookie)
    assert api.get('/api/v1/me/follows',headers=headers(cookie)).json()['source_ids']==[source]
