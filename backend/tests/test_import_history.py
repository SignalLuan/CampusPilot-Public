"""Import history is a bounded, owner-scoped read of persisted reports."""
from types import SimpleNamespace

import pytest
from fastapi import FastAPI

from app.accounts.routes import account_router
from app.accounts.service import AccountService
from app.importing.models import ActivityReport, ImportResource
from app.importing.routes import import_router
from app.importing.service import ImportService
from conftest import ASGIClient
from test_accounts import ORIGIN, headers, register

URL = 'https://www.sysu.edu.cn/news/history.htm'
LOCAL = {'host': '127.0.0.1:8000', 'origin': 'http://127.0.0.1:3000'}
FIELDS = {'id', 'source_url', 'title', 'status', 'activity_status', 'created_at', 'updated_at'}


def fail_dispatch(*args, **kwargs):
    raise AssertionError('A history read must not dispatch or rewrite an import')


def client(service, accounts=None):
    app = FastAPI()
    if accounts:
        app.state.account_service = accounts
        app.include_router(account_router(accounts, ORIGIN))
    app.include_router(import_router(service, SimpleNamespace(submit_manual=fail_dispatch),
                                     accounts=accounts, origin=ORIGIN if accounts else None))
    return app, ASGIClient(app)


def saved(service, *, owner=None, status='queued', activity=None, title=None, origin='manual'):
    report = service.create(URL, queued=True, owner_id=owner, origin=origin)
    report.status = status
    report.body.title = title
    report.body.text = 'PRIVATE_BODY_MUST_NOT_BE_LISTED'
    report.resources = [ImportResource(id='attachment', url=URL, kind='txt', scope='attachment',
                                       text_excerpt='PRIVATE_ATTACHMENT_MUST_NOT_BE_LISTED')]
    report.activity = activity
    service._save(report)
    return report


def test_history_requires_session_and_origin_and_never_lists_other_owners_or_legacy(tmp_path):
    service = ImportService(tmp_path/'imports')
    accounts = AccountService(tmp_path/'accounts.sqlite3')
    app, api = client(service, accounts)
    a, ca = register(app, api, 'history-a')
    b, cb = register(app, api, 'history-b')
    aid, bid = a.json()['user']['id'], b.json()['user']['id']
    owned = saved(service, owner=aid, title='A private title')
    other = saved(service, owner=bid, title='B private title')
    legacy = saved(service, title='Unclaimed legacy')
    automatic = saved(service, origin='automatic', title='Public automatic')

    for context, status in [(headers(), 401), (headers('campuspilot_session=invalid'), 401),
                            (headers(ca, 'https://evil.invalid'), 403),
                            ({**headers(ca), 'sec-fetch-site': 'cross-site'}, 403),
                            ({'host': '127.0.0.1:8000', 'cookie': ca}, 403)]:
        response = api.get('/api/v1/imports', headers=context)
        assert response.status_code == status, response.text
        assert response.headers['cache-control'] == 'no-store'
        assert response.headers['vary'] == 'Cookie'
        assert owned.id not in response.text

    response = api.get('/api/v1/imports', headers=headers(ca))
    assert response.status_code == 200, response.text
    assert response.headers['cache-control'] == 'no-store'
    assert response.headers['vary'] == 'Cookie'
    assert response.json() == {'items': [{'id': owned.id, 'source_url': URL,
                                         'title': 'A private title', 'status': 'queued',
                                         'activity_status': None, 'created_at': owned.created_at,
                                         'updated_at': owned.updated_at}],
                               'total': 1, 'offset': 0, 'limit': 20}
    for hidden in (other.id, legacy.id, automatic.id, aid, bid, 'owner_id', 'PRIVATE_BODY', 'PRIVATE_ATTACHMENT'):
        assert hidden not in response.text
    with accounts.connect() as db:
        db.execute("UPDATE users SET role='admin' WHERE id=?", (bid,))
    admin = api.get('/api/v1/imports', headers=headers(cb))
    assert [item['id'] for item in admin.json()['items']] == [other.id]
    assert admin.json()['total'] == 1


def test_local_history_lists_only_ownerless_manual_reports_and_checks_context(tmp_path):
    service = ImportService(tmp_path/'imports')
    local = saved(service, title='Local report')
    private = saved(service, owner='a'*32)
    automatic = saved(service, origin='automatic')
    _, api = client(service)
    response = api.get('/api/v1/imports', headers=LOCAL)
    assert response.status_code == 200, response.text
    assert [item['id'] for item in response.json()['items']] == [local.id]
    assert response.json()['total'] == 1
    assert private.id not in response.text and automatic.id not in response.text
    assert api.get('/api/v1/imports', headers={'host': 'localhost:3000'}).status_code == 200
    for context in ({}, {'host': 'evil.invalid'}, {**LOCAL, 'origin': 'https://evil.invalid'},
                    {**LOCAL, 'sec-fetch-site': 'cross-site'}):
        denied = api.get('/api/v1/imports', headers=context)
        assert denied.status_code == 403, denied.text
        assert local.id not in denied.text


@pytest.mark.parametrize('query', ['offset=-1', 'offset=2001', 'limit=0', 'limit=51',
                                  'offset=', 'limit=', 'offset=abc', 'limit=1.0',
                                  'limit=%2B1', 'offset=1e2', 'owner_id='+'a'*32,
                                  'user_id=other', 'unknown=1', 'offset=0&offset=1',
                                  'limit=1&limit=2'])
def test_history_rejects_malformed_bounds_duplicates_and_query_spoof(tmp_path, query):
    _, api = client(ImportService(tmp_path/'imports'))
    response = api.get('/api/v1/imports?'+query, headers=LOCAL)
    assert response.status_code == 422, response.text
    assert response.headers['cache-control'] == 'no-store'
    assert response.headers['vary'] == 'Cookie'


def test_history_newest_first_pagination_has_stable_sequence_timestamp_and_id_order(tmp_path):
    service = ImportService(tmp_path/'imports')
    records = [saved(service) for _ in range(5)]
    for i, report in enumerate(records):
        report.created_seq = [None, None, 7, 7, 8][i]
        report.created_at = ['2030-01-01', '2030-01-02', '2026-01-01', '2026-01-01', '2020-01-01'][i]
        service._save(report)
    tied = sorted([records[2].id, records[3].id], reverse=True)
    expected = [records[4].id, *tied, records[1].id, records[0].id]
    _, api = client(service)
    response = api.get('/api/v1/imports?offset=1&limit=2', headers=LOCAL)
    assert response.status_code == 200, response.text
    assert response.json()['total'] == 5
    assert response.json()['offset'] == 1 and response.json()['limit'] == 2
    assert [item['id'] for item in response.json()['items']] == expected[1:3]
    assert [item['id'] for item in service.history()['items']] == expected
    for query, offset, limit in [('offset=2000&limit=50', 2000, 50), ('limit=1', 0, 1)]:
        result = api.get('/api/v1/imports?'+query, headers=LOCAL)
        assert result.status_code == 200
        assert result.json()['offset'] == offset and result.json()['limit'] == limit
        assert result.json()['total'] == 5
        assert len(result.json()['items']) == (0 if offset else 1)


def test_history_survives_restart_preserves_states_and_never_dispatches_or_rewrites(tmp_path, monkeypatch):
    root = tmp_path/'imports'
    service = ImportService(root)
    states = [('queued', 'pending'), ('running', None), ('finished', 'ready'),
              ('failed', 'failed'), ('interrupted', 'unavailable')]
    records = [saved(service, status=status, activity=ActivityReport(status=activity, title='A'*600)
                     if activity else None, title='Body title') for status, activity in states]
    before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in root.iterdir()}
    reopened = ImportService(root, recover_running=False)
    for method in ('_save', 'create', 'run', 'reload_saved'):
        monkeypatch.setattr(reopened, method, fail_dispatch)
    monkeypatch.setattr(reopened.fetcher, 'fetch', fail_dispatch)
    _, api = client(reopened)
    for _ in range(2):
        response = api.get('/api/v1/imports', headers=LOCAL)
        assert response.status_code == 200, response.text
        items = response.json()['items']
        assert [item['id'] for item in items] == [r.id for r in reversed(records)]
        assert [(item['status'], item['activity_status']) for item in items] == list(reversed(states))
        assert all(set(item) == FIELDS for item in items)
        assert items[-2]['title'] == 'Body title'
        assert len(items[0]['title']) == 500
        assert 'PRIVATE_' not in response.text
    assert {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in root.iterdir()} == before
    assert reopened.get(records[1].id).status == 'running'


def test_history_projects_public_urls_and_bounds_titles_without_copying_large_report(tmp_path, monkeypatch):
    service = ImportService(tmp_path/'imports')
    report = saved(service, title='T'*600)
    report.source_url = URL+'?token=PRIVATE_TOKEN&view=1'
    service._save(report)
    # History should never deep-copy or project the complete body/resources.
    monkeypatch.setattr(type(report), 'model_copy', fail_dispatch)
    _, api = client(service)
    response = api.get('/api/v1/imports', headers=LOCAL)
    assert response.status_code == 200, response.text
    item = response.json()['items'][0]
    assert item['source_url'] == URL+'?view=1'
    assert item['title'] == 'T'*500
    assert 'PRIVATE_' not in response.text
    item['title'] = 'changed'
    assert service.history()['items'][0]['title'] == 'T'*500


@pytest.mark.parametrize('offset,limit', [(-1, 20), (2001, 20), (0, 0), (0, 51),
                                         (True, 1), (0, False), ('0', 20), (0, 1.5)])
def test_service_history_validates_bounds(tmp_path, offset, limit):
    service = ImportService(tmp_path/'imports')
    with pytest.raises(ValueError):
        service.history(offset=offset, limit=limit)
