import json

from app.main import create_app
from app.importing.service import ImportService
from conftest import ASGIClient, SCHEMA_PATH
from test_accounts import ORIGIN, headers, register

URL = 'https://www.sysu.edu.cn/news/test.htm'


def setup(public_data, tmp_path):
    public_data.add()
    app = create_app(catalog_path=public_data.catalog_path, data_root=public_data.data_root,
                     schema_path=SCHEMA_PATH, accounts_db_path=tmp_path/'accounts.sqlite3',
                     auth_origin=ORIGIN, import_root=tmp_path/'imports',
                     collection_db_path=tmp_path/'collector.sqlite3')
    app.state.report_coordinator.submit_manual = lambda report_id: None
    api = ASGIClient(app)
    a, ca = register(app, api, 'student-a')
    b, cb = register(app, api, 'student-b')
    return app, api, a.json()['user']['id'], ca, b.json()['user']['id'], cb


def test_member_imports_are_owned_and_not_shared_even_with_admin(public_data, tmp_path):
    app, api, aid, ca, bid, cb = setup(public_data, tmp_path)
    response = api.post('/api/v1/imports', json={'url': URL}, headers=headers(ca))
    assert response.status_code == 202, response.text
    report = response.json()
    assert 'owner_id' not in report
    assert response.headers['cache-control'] == 'no-store'
    path = '/api/v1/imports/' + report['id']
    assert api.get(path, headers=headers(ca)).status_code == 200
    assert api.get(path, headers=headers(cb)).status_code == 404
    with app.state.account_service.connect() as db:
        db.execute("UPDATE users SET role='admin' WHERE id=?", (bid,))
    assert api.get(path, headers=headers(cb)).status_code == 404
    assert api.get(path, headers=headers()).status_code == 401
    saved = json.loads((tmp_path/'imports'/(report['id']+'.json')).read_text(encoding='utf-8'))
    assert saved['owner_id'] == aid
    reopened = ImportService(tmp_path/'imports')
    assert reopened.get(report['id']).owner_id == aid
    assert 'owner_id' not in reopened.get(report['id']).model_dump()
    assert reopened.latest(URL) is None


def test_import_cannot_forge_creator_or_bypass_login_and_origin(public_data, tmp_path):
    app, api, aid, ca, bid, cb = setup(public_data, tmp_path)
    for body, context, status in [({'url':URL}, headers(), 401),
                                  ({'url':URL}, headers(ca, 'https://evil.invalid'), 403),
                                  ({'url':URL,'owner_id':bid}, headers(ca), 422)]:
        result = api.post('/api/v1/imports', json=body, headers=context)
        assert result.status_code == status, result.text
    assert list((tmp_path/'imports').glob('*.json')) == []


def test_public_automatic_reports_and_unclaimed_legacy_records(public_data, tmp_path):
    app, api, aid, ca, bid, cb = setup(public_data, tmp_path)
    service = app.state.import_service
    automatic = service.create(URL, queued=True, origin='automatic')
    legacy = service.create(URL, queued=True)
    assert api.get('/api/v1/imports/'+automatic.id).status_code == 200
    assert api.get('/api/v1/imports/'+legacy.id, headers=headers(ca)).status_code == 404
    with app.state.account_service.connect() as db:
        db.execute("UPDATE users SET role='admin' WHERE id=?", (aid,))
    assert api.get('/api/v1/imports/'+legacy.id, headers=headers(ca)).status_code == 200
    assert service.latest(URL, public_only=True).id == automatic.id


def test_oversized_record_keeps_owner_on_terminal_fallback(tmp_path, monkeypatch):
    import app.importing.service as module
    service = ImportService(tmp_path/'imports')
    record = service.create(URL, queued=True, owner_id='a'*32)
    monkeypatch.setattr(module, 'MAX_REPORT_BYTES', 3000)
    record.body.text = 'x'*10000
    service._save(record)
    recovered = ImportService(tmp_path/'imports').get(record.id)
    assert recovered.status == 'failed'
    assert recovered.owner_id == 'a'*32
    assert service.latest(URL) is None


def test_private_import_never_enriches_public_opportunity(public_data, tmp_path):
    app, api, aid, ca, bid, cb = setup(public_data, tmp_path)
    path = '/api/v1/opportunities/synthetic_001'
    source_url = api.get(path).json()['source']['url']
    report = app.state.import_service.create(URL, queued=True, owner_id=aid)
    report.source_url = source_url
    report.body.text = 'PRIVATE_IMPORT_CONTENT'
    app.state.import_service._save(report)
    response = api.get(path)
    assert 'inspection' not in response.json()['source']
    assert 'PRIVATE_IMPORT_CONTENT' not in response.text
    assert report.id not in response.text


def test_owned_reports_stay_private_when_account_mode_disabled(tmp_path):
    from app.importing.routes import import_router
    from fastapi import FastAPI
    service = ImportService(tmp_path/'imports')
    report = service.create(URL, queued=True, owner_id='a'*32)
    app = FastAPI()
    app.include_router(import_router(service))
    response = ASGIClient(app).get('/api/v1/imports/'+report.id)
    assert response.status_code in (401, 403)
    assert report.id not in response.text


def test_accidental_collection_link_cannot_publish_private_report(public_data, tmp_path):
    from app.collection.config import SOURCES
    from app.collection.html import article_input
    from app.assistant.notices import NoticeResolver
    from test_collection import NOW
    from test_wechat_collection import wechat_html
    from app.importing.models import ImportResource
    app, api, aid, ca, bid, cb = setup(public_data, tmp_path)
    coordinator = app.state.report_coordinator
    url = 'https://mp.weixin.qq.com/s/TestWeChatPublic42'
    item = coordinator.store.save_document(SOURCES[0], url, article_input(wechat_html(), url, SOURCES[0]), NOW)
    report = app.state.import_service.create(url, queued=True, owner_id=aid)
    report.body.text = 'PRIVATE_IMPORT_BODY'
    report.resources = [ImportResource(id='private-resource',url=url,kind='txt',scope='attachment',
                                     text_excerpt='PRIVATE_IMPORT_ATTACHMENT')]
    app.state.import_service._save(report)
    coordinator.store.attach_report(item['id'], report.id, item['fingerprint'])
    detail = api.get('/api/v1/updates/'+item['id'])
    assert detail.status_code == 200
    assert detail.json()['report'] is None
    assert detail.json()['report_id'] is None
    assert report.id not in detail.text
    material = NoticeResolver(lambda:None, coordinator)('collected:'+item['id'])
    assert 'PRIVATE_IMPORT_' not in json.dumps(material)
