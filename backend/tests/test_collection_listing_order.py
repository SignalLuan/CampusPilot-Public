"""Public listing order: published date first, discovery time only as a tiebreak.

All fixtures are written straight to a private temporary store; nothing is fetched
and no real runtime database is touched.
"""
from datetime import datetime, timedelta, timezone

from app.collection.config import Source
from app.collection.store import CollectionStore

NOW = datetime(2026, 11, 26, tzinfo=timezone.utc)
SOURCE = Source('synthetic-source', '合成教务部', 'https://jwb.sysu.edu.cn/newscenter/notice', allow_wechat=True)
UNSET = object()


def save(store, n, published=UNSET, *, at=NOW):
    """Write one minimal notice; published=UNSET leaves the metadata key out."""
    metadata = {'original_title': f'合成公告{n}', 'publisher': '合成学院'}
    if published is not UNSET:
        metadata['published_date'] = published
    url = f'https://{SOURCE.host}/article/{n}'
    return store.save_document(SOURCE, url, {'text': f'合成公告{n}公开正文。', 'metadata': metadata}, at)


def titles(items):
    return [item['title'] for item in items]


def test_listing_uses_published_date_not_discovery_order(tmp_path):
    store = CollectionStore(tmp_path / 'state.sqlite3')
    # Discovery order is deliberately the reverse of published order.
    save(store, 1, '2025-10-01', at=NOW)
    save(store, 2, '2026-11-25', at=NOW + timedelta(hours=1))
    save(store, 3, '2026-11-20', at=NOW + timedelta(hours=2))
    assert titles(store.list_items()) == ['合成公告2', '合成公告3', '合成公告1']
    readonly = CollectionStore(store.path, readonly=True)
    assert titles(readonly.list_items()) == titles(store.list_items())


def test_listing_orders_across_month_and_year_boundaries(tmp_path):
    store = CollectionStore(tmp_path / 'state.sqlite3')
    save(store, 1, '2025-12-31')
    save(store, 2, '2026-01-01')
    save(store, 3, '2024-02-29')
    save(store, 4, '2026-10-05')
    assert titles(store.list_items()) == ['合成公告4', '合成公告2', '合成公告1', '合成公告3']


def test_same_published_day_keeps_a_stable_order(tmp_path):
    store = CollectionStore(tmp_path / 'state.sqlite3')
    save(store, 1, '2026-11-20')
    save(store, 2, '2026-11-20')
    first = store.list_items()
    second = store.list_items()
    assert [item['id'] for item in first] == [item['id'] for item in second]
    assert [item['id'] for item in first] == sorted(item['id'] for item in first)


def test_unknown_published_dates_sort_after_known_dates(tmp_path):
    store = CollectionStore(tmp_path / 'state.sqlite3')
    save(store, 1, '2026-01-01')
    save(store, 2, None)
    save(store, 3, '')
    save(store, 4, '   ')
    save(store, 5, '2026-13-45')
    save(store, 6, '下周三')
    save(store, 7)                    # key absent
    save(store, 8, '2026-02-30')      # shape-valid but not a real calendar day
    save(store, 9, '2026/11/20')
    items = store.list_items()
    assert items[0]['title'] == '合成公告1'
    assert len(items) == 9
    # Every unknown record is behind the only known one, in a deterministic tail.
    assert sorted(titles(items[1:])) == sorted(f'合成公告{n}' for n in (2, 3, 4, 5, 6, 7, 8, 9))


def test_listing_window_is_applied_after_published_date_order(tmp_path):
    store = CollectionStore(tmp_path / 'state.sqlite3')
    base = datetime(2025, 1, 1, tzinfo=timezone.utc)
    # 205 notices: notice n is published on base+n days, discovered in the opposite
    # order, so ordering by discovery time first would evict the five newest dates.
    for n in range(205):
        save(store, n, (base + timedelta(days=n)).date().isoformat(), at=NOW + timedelta(minutes=205 - n))
    items = store.list_items()
    assert len(items) == 200
    assert titles(items)[:5] == [f'合成公告{n}' for n in (204, 203, 202, 201, 200)]
    assert titles(items)[-1] == '合成公告5'
    assert {f'合成公告{n}' for n in range(5)}.isdisjoint(titles(items))
