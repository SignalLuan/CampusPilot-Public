from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import FastAPI

from app.collection.config import SOURCES
from app.collection.routes import collection_router
from app.collection.shared_feed import SharedPublicFeed
from app.collection.store import CollectionStore
from conftest import ASGIClient
from test_collection import NOW


def make_store(tmp_path, count=205):
    store = CollectionStore(tmp_path / 'collector.sqlite3')
    for n in range(count):
        store.save_document(SOURCES[0], f'https://mp.weixin.qq.com/s/synthetic-{n}',
            {'text': f'合成公开原文{n}', 'metadata': {'original_title': f'公告{n}', 'publisher': '合成学院',
             'published_date': (NOW - timedelta(days=n)).date().isoformat()}}, NOW)
    return store


def test_retained_records_beyond_200_are_paginated_and_detail_stays_readable(tmp_path):
    store = make_store(tmp_path)
    app = FastAPI(); app.include_router(collection_router(store.path))
    api = ASGIClient(app)
    before = store.path.read_bytes()
    legacy = api.get('/api/v1/updates').json()
    assert len(legacy['items']) == legacy['total'] == 200
    assert legacy['pagination'] == {'offset': 0, 'limit': 200, 'total': 205, 'has_more': True}
    first = api.get('/api/v1/updates?offset=0&limit=200').json()
    last = api.get('/api/v1/updates?offset=200&limit=200').json()
    assert first['total'] == last['total'] == 205
    assert len(last['items']) == 5 and not last['pagination']['has_more']
    assert last['items'][-1]['title'] == '公告204'
    old_id = last['items'][-1]['id']
    assert api.get('/api/v1/updates/' + old_id).json()['source_text'] == '合成公开原文204'
    assert len({item['id'] for item in first['items'] + last['items']}) == 205
    assert store.count_items(source_ids=(SOURCES[0].id,)) == 205
    assert store.list_items(offset=200, limit=200)[-1]['id'] == old_id
    assert api.get('/api/v1/updates?offset=205').json()['items'] == []
    for query in ('limit=201', 'limit=0', 'offset=-1'):
        assert api.get('/api/v1/updates?' + query).status_code == 422
    assert store.path.read_bytes() == before


def test_shared_feed_reads_all_pages_and_preserves_cached_old_documents(tmp_path):
    store = make_store(tmp_path)
    app = FastAPI(); app.include_router(collection_router(store.path))
    api = ASGIClient(app); calls = []; now = [0]
    def fetch(path):
        calls.append(path)
        return api.get(path).json()
    feed = SharedPublicFeed('http://127.0.0.1:8000', store.path, fetch_json=fetch, clock=lambda: now[0])
    assert len(feed.listing()['items']) == 205
    documents = feed.documents()
    assert len(documents) == 205 and documents[-1]['text'] == '合成公开原文204'
    details = sum('/updates/' in p for p in calls)
    now[0] = 61
    assert feed.documents() == documents
    assert sum('/updates/' in p for p in calls) == details
    assert any(parse_qs(urlsplit(path).query).get('offset') == ['200'] for path in calls)


def test_shared_feed_rejects_incomplete_or_over_safety_limit_pages(tmp_path):
    def fetch(path):
        if '?' in path: raise OSError('offline')
        return {'items': [{'id': 'a'*32}], 'total': 1,
                'pagination': {'offset': 0, 'limit': 1, 'total': 2, 'has_more': True}}
    feed = SharedPublicFeed('http://127.0.0.1:8000', tmp_path/'unused', fetch_json=fetch)
    with pytest.raises(OSError): feed.listing()
    feed.fetch = lambda path: {'items': [], 'pagination': {'offset': 0, 'limit': 200, 'total': 1000000, 'has_more': True}}
    with pytest.raises(OSError): feed.listing()


def test_shared_local_merge_counts_unique_records_and_sorts_calendar_dates(tmp_path):
    store = make_store(tmp_path, 205)
    local = [store.public_item(row['id']) for row in store.list_items(limit=10000)]
    shared = [{**local[-1], 'updated_at': '2099-01-01'},
              {**local[0], 'id': 'a'*32, 'published_date': '2098-01-01'},
              {**local[0], 'id': 'b'*32, 'published_date': '2026-02-30'}]
    class Feed:
        def listing(self):
            return {'items': shared, 'state': {'sources': [], 'unread_candidates': 3,
                    'failed_candidates': 2, 'processing': {'running': True, 'queued': 4, 'analyzing': False}}}
    app = FastAPI(); app.include_router(collection_router(store.path, public_feed=Feed()))
    api = ASGIClient(app)
    first = api.get('/api/v1/updates?offset=0&limit=200').json()
    last = api.get('/api/v1/updates?offset=200&limit=200').json()
    assert first['total'] == last['total'] == 207
    assert first['items'][0]['id'] == 'a'*32
    assert last['items'][-1]['id'] == 'b'*32
    assert last['items'][-2]['id'] == local[-1]['id']
    assert len({item['id'] for item in first['items'] + last['items']}) == 207
    assert first['state']['processing']['queued'] == 4
    assert first['state']['processing']['running'] is True
    assert first['state']['unread_candidates'] == 3
    assert first['state']['failed_candidates'] == 2
    assert api.post('/api/v1/updates/' + local[0]['id'] + '/retry', json={}).status_code == 403
