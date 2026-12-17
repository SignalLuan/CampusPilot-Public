import json

from app.main import create_app
from app.collection.config import SOURCES
from app.collection.html import article_input
from app.collection.store import CollectionStore
from conftest import ASGIClient, SCHEMA_PATH, NOW
from test_wechat_collection import wechat_html
from test_personal_matching import profile


def setup(public_data, tmp_path):
    public_data.add()
    database = tmp_path/'collector.sqlite3'
    app = create_app(catalog_path=public_data.catalog_path, data_root=public_data.data_root,
                     schema_path=SCHEMA_PATH, collection_db_path=database)
    return app, ASGIClient(app), database


def headers(origin='http://localhost:3000'):
    return {'host':'127.0.0.1:8000', 'origin':origin, 'content-type':'application/json'}


def test_private_profile_roundtrip_and_public_data_stays_public(public_data, tmp_path):
    app, api, database = setup(public_data, tmp_path)
    assert api.get('/api/v1/personal', headers=headers()).json()['profile'] is None
    assert not app.state.personal_service.path.exists()
    secret = '个人秘密标识-测试-unique'
    saved = api.request('PUT', '/api/v1/personal', json=profile(goals=secret, interests='科研'), headers=headers())
    assert saved.status_code == 200
    assert saved.headers['cache-control'] == 'no-store'
    assert len(saved.json()['matches']) == 1
    assert saved.json()['matches'][0]['primary_category'] == '科研升学'
    assert api.get('/api/v1/personal', headers=headers()).json()['profile']['goals'] == secret
    assert secret not in api.get('/api/v1/opportunities').text
    assert secret not in api.get('/api/v1/updates').text
    assert api.request('DELETE', '/api/v1/personal', headers=headers()).json()['profile'] is None
    assert secret not in api.get('/api/v1/personal', headers=headers()).text
    assert not database.exists()  # matching never initializes a collector database


def test_private_endpoint_rejects_foreign_origin_host_and_invalid_json(public_data, tmp_path):
    app, api, _ = setup(public_data, tmp_path)
    for method in ['GET','PUT','DELETE']:
        response = api.request(method, '/api/v1/personal', json=profile(), headers=headers('https://attacker.test'))
        assert response.status_code == 403
    assert api.get('/api/v1/personal').status_code == 403  # testserver Host is not loopback
    for payload in [dict(interests='篮球'), profile(unknown='x'), profile(needs=123), profile(goals='x'*2001)]:
        assert api.request('PUT','/api/v1/personal',json=payload,headers=headers()).status_code == 422
    assert api.request('PUT','/api/v1/personal',content='x'*131073,headers=headers()).status_code == 413
    assert api.request('PUT','/api/v1/personal',json=profile(),headers={'host':'127.0.0.1:8000','content-type':'text/plain'}).status_code == 415
    assert not app.state.personal_service.path.exists()


def test_background_reader_uses_current_public_sources_and_raw_text(public_data, tmp_path):
    app, api, database = setup(public_data, tmp_path)
    store = CollectionStore(database)
    url = 'https://mp.weixin.qq.com/s/PrivateMatchingExample'
    prepared = article_input(wechat_html(), url, SOURCES[0])
    prepared['text'] += '\n机器人科研项目招募。'
    row = store.save_document(SOURCES[0], url, prepared, NOW)
    api.request('PUT','/api/v1/personal',json=profile(interests='机器人'),headers=headers())
    snapshot = app.state.personal_service.get()
    match = next(m for m in snapshot['matches'] if m['key']=='collected:'+row['id'])
    assert match['status']=='related'
    assert match['reasons'][0]['excerpt'] in prepared['text']
    with store.connect() as db:
        assert db.execute('SELECT count(*) FROM attempts').fetchone()[0] == 0


def test_profile_accepts_bounded_large_chinese_evaluation_fields(public_data,tmp_path):
    _,api,_=setup(public_data,tmp_path)
    content=profile(**{key:'学'*2000 for key in ('goals','ideas','strengths','focus','interests','needs','avoid')},
                    evaluation={key:'学'*2000 for key in ('skill_level','weekly_hours','school','college','graduation_year')})
    response=api.request('PUT','/api/v1/personal',json=content,headers=headers())
    assert response.status_code==200
    assert response.json()['profile']['evaluation']['skill_level']=='学'*2000


def test_personal_scanner_is_in_real_application_lifespan(public_data, tmp_path):
    import asyncio
    app, api, _ = setup(public_data, tmp_path)
    # Avoid starting the independent paid report queue in this lifecycle check.
    app.state.report_coordinator.start = lambda: None
    app.state.report_coordinator.stop = lambda: None
    async def run():
        async with app.router.lifespan_context(app):
            assert app.state.personal_service.thread.is_alive()
        assert not app.state.personal_service.thread.is_alive()
    asyncio.run(run())
