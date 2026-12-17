from app.main import create_app
from app.collection.config import SOURCES
from app.collection.html import article_input
from app.collection.store import CollectionStore
from conftest import ASGIClient, SCHEMA_PATH
from test_collection import NOW
from test_wechat_collection import wechat_html
from dataclasses import replace


def client(public_data, database):
    return ASGIClient(create_app(catalog_path=public_data.catalog_path, data_root=public_data.data_root,
                                schema_path=SCHEMA_PATH, collection_db_path=database))


def test_collection_api_is_read_only_and_does_not_create_a_database(public_data, tmp_path):
    path = tmp_path / 'missing.sqlite3'
    api = client(public_data, path)
    response = api.get('/api/v1/updates')
    assert response.status_code == 200
    assert response.json()['items'] == []
    assert response.json()['mode'] == 'automatically_collected'
    assert not path.exists()
    assert api.post('/api/v1/updates').status_code == 405
    assert api.get('/api/v1/updates/not-an-id').status_code == 404


def test_collection_api_reads_new_records_without_restart_and_no_paths(public_data, tmp_path):
    path = tmp_path / 'collector.sqlite3'
    store = CollectionStore(path)
    api = client(public_data, path)
    assert api.get('/api/v1/updates').json()['total'] == 0
    source = SOURCES[0]
    url = 'https://mp.weixin.qq.com/s/TestWeChatPublic42'
    item = store.save_document(source, url, article_input(wechat_html(), url, source), NOW)
    response = api.get('/api/v1/updates')
    assert response.status_code == 200
    assert response.json()['total'] == 1
    assert 'source_text' not in response.json()['items'][0]
    detail = api.get('/api/v1/updates/' + item['id'])
    assert detail.status_code == 200
    assert '12月1日' in detail.json()['source_text']
    assert str(tmp_path) not in detail.text
    assert detail.json()['human_review_status'] == 'pending'


def test_retired_source_is_not_exposed_as_a_current_wechat_detail(public_data,tmp_path):
    path=tmp_path/'collector.sqlite3';store=CollectionStore(path)
    source=replace(SOURCES[0],id='retired')
    url='https://mp.weixin.qq.com/s/TestRetiredArticle'
    item=store.save_document(source,url,article_input(wechat_html(),url,source),NOW)
    api=client(public_data,path)
    assert api.get('/api/v1/updates').json()['total']==0
    assert api.get('/api/v1/updates/'+item['id']).status_code==404


# --- WB-002: explicit retry of one failed automatic record -------------------

def retry_client(public_data, database, generator=None, import_root=None):
    app = create_app(catalog_path=public_data.catalog_path, data_root=public_data.data_root,
                     schema_path=SCHEMA_PATH, collection_db_path=database, import_root=import_root)
    if generator is not None:
        app.state.import_service.activity_generator = generator
    return app, ASGIClient(app)


def failed_automatic(tmp_path, database, *, number=1):
    """Build exactly the record shape the screenshot shows: failed report, still linked."""
    from app.collection.worker import Collector
    from app.importing.models import Body
    from app.importing.service import ImportService
    from app.importing.activity import activity_state
    import hashlib
    source = SOURCES[0]
    url = f'https://mp.weixin.qq.com/s/RetryNotice{number:04}'
    prepared = article_input(wechat_html(), url, source)
    row = {'id': hashlib.sha256(url.encode()).hexdigest()[:32],
           'fingerprint': hashlib.sha256(prepared['text'].encode()).hexdigest()}
    store = CollectionStore(database)
    Collector(store, tmp_path).snapshot(row, prepared)
    record = store.save_document(source, url, prepared, NOW)
    imports = ImportService(tmp_path / 'runtime_data/imports')
    report = imports.create(url, queued=True, origin='automatic', version_fingerprint=record['fingerprint'])
    report.status = 'failed'
    report.body = Body(status='read', text=prepared['text'], sha256=hashlib.sha256(prepared['text'].encode()).hexdigest())
    report.activity = activity_state('unavailable', '服务进程未配置 DeepSeek API 密钥，未生成自动活动报告。')
    report.notes.append('原文与读取结果已保留。')
    imports._save(report)
    store.attach_report(record['id'], report.id, record['fingerprint'])
    store.report_state(record['id'], 'failed', '服务进程未配置 DeepSeek API 密钥，未生成自动活动报告。', fingerprint=record['fingerprint'])
    return store, record, report


class ConfiguredGenerator:
    configured = True

    def __init__(self):
        self.calls = []

    def generate(self, report):
        from app.importing.models import ActivityReport, ActivitySection, ActivityItem, ActivityEvidence
        self.calls.append(report.id)
        return ActivityReport(status='ready', method='deepseek', sections=[ActivitySection(
            id='overview', title='活动概况', availability='provided',
            items=[ActivityItem(text='合成概况', evidence=[ActivityEvidence(source_id='body', excerpt=report.body.text[:12])])])])


RETRY_HOST = {'host': '127.0.0.1:8000'}


def retry_post(api, url, **kwargs):
    """The retry route only accepts a loopback Host, as the local page sends."""
    headers = dict(kwargs.pop('headers', {}))
    headers.setdefault('host', RETRY_HOST['host'])
    return api.post(url, headers=headers, **kwargs)


def test_retry_endpoint_creates_a_new_linked_report_and_keeps_the_old_one(public_data, tmp_path):
    database = tmp_path / 'collector.sqlite3'
    store, record, old = failed_automatic(tmp_path, database)
    generator = ConfiguredGenerator()
    app, api = retry_client(public_data, database, generator)
    response = retry_post(api, f"/api/v1/updates/{record['id']}/retry", json={
        'expected_report_id': old.id, 'expected_fingerprint': record['fingerprint']})
    assert response.status_code == 202
    payload = response.json()
    assert payload['id'] != old.id
    current = store.get(record['id'])
    assert current['report_id'] == payload['id']
    assert store.report_link(payload['id']) == (record['id'], record['fingerprint'])
    assert app.state.import_service.get(old.id).status == 'failed'
    assert app.state.import_service.get(old.id).activity.status == 'unavailable'
    assert generator.calls == [payload['id']]
    assert store.get(record['id'])['status'] == 'validated'
    assert any(old.id in note for note in app.state.import_service.get(payload['id']).notes)


def test_retry_endpoint_refuses_stale_expectations_and_a_finished_record(public_data, tmp_path):
    database = tmp_path / 'collector.sqlite3'
    store, record, old = failed_automatic(tmp_path, database)
    generator = ConfiguredGenerator()
    app, api = retry_client(public_data, database, generator)
    url = f"/api/v1/updates/{record['id']}/retry"
    assert retry_post(api, url, json={'expected_report_id': old.id, 'expected_fingerprint': 'f' * 64}).status_code == 409
    assert retry_post(api, url, json={'expected_report_id': 'a' * 32, 'expected_fingerprint': record['fingerprint']}).status_code == 409
    assert generator.calls == []
    assert store.get(record['id'])['report_id'] == old.id

    first = retry_post(api, url, json={'expected_report_id': old.id, 'expected_fingerprint': record['fingerprint']})
    assert first.status_code == 202
    replay = retry_post(api, url, json={'expected_report_id': old.id, 'expected_fingerprint': record['fingerprint']})
    assert replay.status_code == 409
    assert replay.json()['error']['code'] == 'link_changed'
    assert generator.calls == [first.json()['id']]


def test_retry_endpoint_rejects_bad_requests_without_leaking_details(public_data, tmp_path):
    database = tmp_path / 'collector.sqlite3'
    store, record, old = failed_automatic(tmp_path, database)
    app, api = retry_client(public_data, database, ConfiguredGenerator())
    good = {'expected_report_id': old.id, 'expected_fingerprint': record['fingerprint']}
    url = f"/api/v1/updates/{record['id']}/retry"
    assert retry_post(api, url, json={}).status_code == 422
    assert retry_post(api, url, json={**good, 'extra': 1}).status_code == 422
    assert retry_post(api, url, json={'expected_report_id': 5, 'expected_fingerprint': record['fingerprint']}).status_code == 422
    assert retry_post(api, url, data='not json', headers={'content-type': 'text/plain'}).status_code == 415
    assert retry_post(api, url, content=b'x' * 8193, headers={'content-type': 'application/json'}).status_code == 413
    assert retry_post(api, '/api/v1/updates/not-an-id/retry', json=good).status_code == 404
    assert retry_post(api, '/api/v1/updates/' + 'b' * 32 + '/retry', json=good).status_code == 404
    untrusted = retry_post(api, url, json=good, headers={'host': 'example.com'})
    assert untrusted.status_code == 403
    assert untrusted.json()['error']['code'] == 'untrusted_context'
    for response in (untrusted, retry_post(api, url, json={})):
        assert str(tmp_path) not in response.text
        assert old.id not in response.text


def test_retry_endpoint_reports_unavailable_generation_and_get_never_retries(public_data, tmp_path):
    database = tmp_path / 'collector.sqlite3'
    store, record, old = failed_automatic(tmp_path, database)
    app, api = retry_client(public_data, database)  # no configured generator
    url = f"/api/v1/updates/{record['id']}/retry"
    assert api.get('/api/v1/updates/' + record['id']).status_code == 200
    assert store.get(record['id'])['report_id'] == old.id
    response = retry_post(api, url, json={'expected_report_id': old.id, 'expected_fingerprint': record['fingerprint']})
    assert response.status_code == 503
    assert response.json()['error']['code'] == 'generation_unavailable'
    assert store.get(record['id'])['report_id'] == old.id
    assert len(app.state.import_service.reports) == 1


# --- WB-002: a malformed meta row must not break the public listing -----------

def test_updates_listing_survives_a_malformed_meta_row(public_data, tmp_path):
    database = tmp_path / 'collector.sqlite3'
    app, api = retry_client(public_data, database)
    with CollectionStore(database).connect() as db:
        db.execute("INSERT OR REPLACE INTO meta VALUES ('wb002_note','not json at all')")
        db.execute("INSERT OR REPLACE INTO meta VALUES ('live_enabled','true')")
    response = api.get('/api/v1/updates')
    assert response.status_code == 200
    payload = response.json()
    assert payload['state']['paid_paused'] is False
    assert payload['state']['live_enabled'] is True
    assert isinstance(payload['items'], list)
    assert isinstance(payload['total'], int)
    assert 'not json' not in response.text
