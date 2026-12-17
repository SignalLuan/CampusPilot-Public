from datetime import datetime, timedelta, timezone

import pytest

from app.accounts.service import AccountService
from app.collection.config import SOURCES, Source
from app.collection.store import CollectionStore
from app.collection.window import CollectionWindow
from app.subscriptions.collection import RegisteredSourceCollector
from app.subscriptions.service import SubscriptionService

WX = next(s.id for s in SOURCES if s.wechat_only)
OFFICIAL = next(s.id for s in SOURCES if not s.wechat_only)
SOURCE = Source('wx-month', '合成公众号', 'https://mp.weixin.qq.com/s/seed000', allow_wechat=True,
                list_class=None, expected_account='合成公众号', wechat_only=True)
A, B = 'a' * 32, 'b' * 32
NOW = datetime(2026, 12, 3, 4, tzinfo=timezone.utc)


def accounts_at(tmp_path, when=NOW):
    current = [when.timestamp()]
    accounts = AccountService(tmp_path / 'accounts.sqlite3', clock=lambda: current[0])
    with accounts.connect() as db:
        db.executemany('INSERT INTO users(id,username,password_hash) VALUES(?,?,?)',
                       [(A, 'alice', 'unused'), (B, 'bob', 'unused')])
    return accounts, current


@pytest.mark.parametrize(('when', 'lower'), [
    ('2026-12-02T16:30:00+00:00', '2026-11-03T00:00:00+08:00'),
    ('2026-03-31T04:00:00+00:00', '2026-02-28T00:00:00+08:00'),
    ('2024-03-31T04:00:00+00:00', '2024-02-29T00:00:00+08:00'),
    ('2026-01-01T04:00:00+00:00', '2025-12-01T00:00:00+08:00'),
])
def test_new_wechat_follow_has_calendar_month_window_and_owner_boundary(tmp_path, when, lower):
    accounts, _ = accounts_at(tmp_path, datetime.fromisoformat(when))
    service = SubscriptionService(accounts)
    service.replace_follows(A, [WX, OFFICIAL])
    assert service.collection_start(WX) == lower
    assert service.collection_followed_at(WX) == datetime.fromisoformat(when).astimezone(
        datetime.fromisoformat(lower).tzinfo).replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    day = datetime.fromisoformat(lower).date()
    document = {'key': 'collected:one', 'source_ids': [WX], 'published_date': day.isoformat()}
    assert service.allows_document(A, document)
    assert not service.allows_document(A, {**document, 'published_date': (day-timedelta(days=1)).isoformat()})
    assert not service.allows_document(B, document)
    assert service.collection_start(OFFICIAL) == datetime.fromisoformat(when).astimezone(
        datetime.fromisoformat(lower).tzinfo).replace(hour=0, minute=0, second=0, microsecond=0).isoformat()


def test_old_follow_is_preserved_but_second_user_gets_month_and_does_not_reset_first(tmp_path):
    accounts, current = accounts_at(tmp_path)
    service = SubscriptionService(accounts)
    with accounts.connect() as db:
        db.execute('INSERT INTO follows VALUES(?,?)', (A, WX))
        db.execute('INSERT INTO follow_collection_starts VALUES(?,?,?)', (A, WX, '2026-12-02T00:00:00+08:00'))
    service = SubscriptionService(accounts)
    service.replace_follows(B, [WX])
    assert service.collection_start(WX) == '2026-11-03T00:00:00+08:00'
    assert service.collection_followed_at(WX) == '2026-12-02T00:00:00+08:00'
    assert not service.allows_document(A, {'key': 'collected:one', 'source_ids': [WX], 'published_date': '2026-11-10'})
    current[0] += 10*86400
    service.replace_follows(B, [])
    service.replace_follows(B, [WX])
    assert SubscriptionService(accounts).collection_start(WX) == '2026-11-03T00:00:00+08:00'


class Follows:
    start = '2026-12-02T00:00:00+08:00'
    def collector_sources(self): return (SOURCE,)
    def collection_start(self, source_id): return self.start


def html(day):
    return f'<h1>通知</h1><a id="js_name">合成公众号</a><span id="publish_time">{day}</span><div id="js_content"><p>学生公开活动报名通知，请按原文核对。</p></div>'


def test_new_earlier_follow_revisits_excluded_article_despite_recent_success_and_retries_safely(tmp_path):
    follows = Follows()
    current = [NOW]
    fail = [False]
    url = 'https://mp.weixin.qq.com/s/old000'
    def fetch(url, source):
        if fail[0]: raise ValueError('wechat_verification_required')
        return html('2026-11-15')
    collector = RegisteredSourceCollector(follows, tmp_path/'collection.sqlite3', tmp_path/'snapshots',
        fetcher=fetch, discovery=lambda s: {'urls': [url], 'state': 'checked'}, clock=lambda: current[0])
    assert collector.run_once()
    store = CollectionStore(collector.database)
    windows = CollectionWindow(store)
    assert store.count_items() == 0
    assert windows.last_success(SOURCE.id) == NOW
    follows.start = '2026-11-03T00:00:00+08:00'
    current[0] += timedelta(minutes=1)
    fail[0] = True
    assert collector.run_once(), 'new follow must not wait for previous next_check'
    assert windows.last_success(SOURCE.id) == NOW
    assert collector.details(SOURCE.id)['backfill_state'] == 'retrying'
    assert not collector.run_once(), 'failed backfill must observe retry schedule'
    current[0] += timedelta(hours=2)
    fail[0] = False
    assert collector.run_once()
    assert [r['url'] for r in store.list_items()] == [url]
    assert windows.last_success(SOURCE.id) == current[0]
    assert collector.details(SOURCE.id)['backfill_state'] == 'checked'
    assert collector.details(SOURCE.id)['window_start_at'] == follows.start
    assert all(row['processing_reason'] == 'source_text_only' for row in store.list_items())


def test_limited_backfill_stays_pending_and_retry_includes_month_not_only_recent_day(tmp_path):
    follows = Follows()
    follows.start = '2026-11-03T00:00:00+08:00'
    current = [NOW]
    discovery = ['limited']
    collector = RegisteredSourceCollector(follows, tmp_path/'collection.sqlite3', tmp_path/'snapshots',
        fetcher=lambda u,s: html('2026-11-20'),
        discovery=lambda s: {'urls': [], 'state': discovery[0]}, clock=lambda: current[0])
    assert collector.run_once()
    assert collector.details(SOURCE.id)['backfill_state'] == 'limited'
    assert CollectionWindow(CollectionStore(collector.database)).last_success(SOURCE.id) is None
    current[0] += timedelta(days=3)
    discovery[0] = 'checked'
    collector.discovery = lambda s: {'urls': ['https://mp.weixin.qq.com/s/missed000'], 'state': 'checked'}
    assert collector.run_once()
    assert CollectionStore(collector.database).count_items() == 1


def test_legacy_window_schema_expands_floor_without_losing_success_on_failed_attempt(tmp_path):
    store = CollectionStore(tmp_path/'collection.sqlite3')
    with store.connect() as db:
        db.execute('CREATE TABLE collection_windows(source_id TEXT PRIMARY KEY,start_at TEXT NOT NULL,successful_through TEXT)')
        db.execute('INSERT INTO collection_windows VALUES(?,?,?)', (SOURCE.id, '2026-12-02T00:00:00+08:00', NOW.isoformat()))
    windows = CollectionWindow(store)
    later = NOW + timedelta(days=2)
    assert windows.begin(SOURCE.id, later, '2026-11-03T00:00:00+08:00') == datetime.fromisoformat('2026-11-03T00:00:00+08:00')
    assert windows.last_success(SOURCE.id) == NOW
    assert windows.begin(SOURCE.id, later+timedelta(days=1), '2026-11-03T00:00:00+08:00') == datetime.fromisoformat('2026-11-03T00:00:00+08:00')
    windows.complete(SOURCE.id, later+timedelta(days=1))
    assert windows.begin(SOURCE.id, later+timedelta(days=4), '2026-11-03T00:00:00+08:00') == datetime.fromisoformat('2026-11-03T00:00:00+08:00')


def test_new_source_connect_assigns_month_inside_registration_transaction(tmp_path):
    from app.subscriptions.verifier import SourceVerificationService
    accounts, _ = accounts_at(tmp_path)
    service = SubscriptionService(accounts)
    name, url = 'Month Synthetic', 'https://mp.weixin.qq.com/s/month-synthetic000'
    verifier = SourceVerificationService(service, lambda request: {
        'state': 'needs_review', 'message': 'Readable', 'evidence': [],
        'source_hint': {'name': name, 'url': url}})
    request = service.submit(A, name, url, '')['requests'][0]
    assert verifier.run_once()
    connected = service.connect(A, request['id'])['requests'][0]
    assert service.collection_start(connected['source_id']) == '2026-11-03T00:00:00+08:00'
    assert service.follows(A)['source_ids'] == [connected['source_id']]


def test_expanded_window_only_reopens_matching_source_date_exclusions(tmp_path):
    store = CollectionStore(tmp_path/'collection.sqlite3')
    windows = CollectionWindow(store)
    windows.begin(SOURCE.id, NOW, '2026-12-02T00:00:00+08:00')
    windows.complete(SOURCE.id, NOW)
    other = Source('wx-other', 'Other', SOURCE.list_url)
    urls = ['https://mp.weixin.qq.com/s/' + name for name in ('dated000', 'failed000', 'saved000')]
    store.discover(SOURCE, urls, NOW)
    store.discover(other, [urls[0]], NOW)
    store.candidate_done(urls[0], NOW, 'outside_collection_window', source_id=SOURCE.id)
    store.candidate_done(urls[0], NOW, 'outside_collection_window', source_id=other.id)
    store.candidate_done(urls[1], NOW, 'wechat_verification_required', source_id=SOURCE.id)
    store.candidate_done(urls[2], NOW, source_id=SOURCE.id)
    windows.begin(SOURCE.id, NOW+timedelta(minutes=1), '2026-11-03T00:00:00+08:00')
    with store.connect() as db:
        states = {(row['source_id'], row['url']): (row['last_attempt'], row['error_code'])
                  for row in db.execute('SELECT * FROM account_candidates')}
    assert states[SOURCE.id, urls[0]] == (None, None)
    assert states[other.id, urls[0]] == (NOW.isoformat(), 'outside_collection_window')
    assert states[SOURCE.id, urls[1]] == (NOW.isoformat(), 'wechat_verification_required')
    assert states[SOURCE.id, urls[2]] == (NOW.isoformat(), None)


def test_historical_backfill_stays_readable_without_automatic_paid_report_but_explicit_report_runs(tmp_path):
    import json
    from app.importing.service import ImportService
    from app.processing import ReportCoordinator
    from test_unified_reports import Generator
    follows = Follows()
    follows.start = '2026-11-03T00:00:00+08:00'
    follows.collection_followed_at = lambda source_id: '2026-12-03T00:00:00+08:00'
    older, fresh = ['https://mp.weixin.qq.com/s/' + suffix for suffix in ('history000', 'fresh000')]
    collector = RegisteredSourceCollector(follows, tmp_path/'collection.sqlite3', tmp_path/'snapshots',
        fetcher=lambda u,s: html('2026-11-20' if u == older else '2026-12-03'),
        discovery=lambda s: {'urls': [older, fresh], 'state': 'checked'}, clock=lambda: NOW)
    assert collector.run_once()
    store = CollectionStore(collector.database)
    by_url = {row['url']: row for row in store.list_items()}
    assert by_url[older]['source_text']
    assert json.loads(by_url[older]['metadata']).get('initial_follow_backfill') is True
    assert by_url[older]['status'] == 'needs_review'
    assert by_url[older]['processing_reason'] == 'historical_backfill_text_only'
    with store.connect() as db:
        assert db.execute('SELECT status FROM versions WHERE notice_id=?', (by_url[older]['id'],)).fetchone()[0] == 'needs_review'
    generator = Generator()
    class NoNetwork:
        def fetch(self, *args): raise AssertionError('must reuse snapshots')
    imports = ImportService(tmp_path/'imports', fetcher=NoNetwork(), activity_generator=generator)
    coordinator = ReportCoordinator(imports, store, tmp_path, sources_provider=lambda: (SOURCE,),
        snapshot_root_provider=lambda row: collector.root, automatic_source_ids_provider=lambda: (SOURCE.id,))
    coordinator.scan()
    assert store.get(by_url[older]['id'])['report_id'] is None
    assert coordinator.jobs.qsize() == 1
    assert coordinator.drain_once()
    assert len(generator.calls) == 1
    coordinator.scan()
    assert not coordinator.drain_once()
    coordinator.automatic_notice_filter = lambda row: False
    coordinator.scan()
    coordinator.automatic_notice_filter = lambda row: True
    coordinator.scan()
    assert store.get(by_url[older]['id'])['status'] == 'needs_review'
    explicit = coordinator.submit_notice(by_url[older]['id'])
    assert coordinator.drain_once()
    assert imports.get(explicit.id).activity.status == 'ready'
    assert len(generator.calls) == 2


def test_base_wechat_request_exposes_month_progress_without_new_endpoint(tmp_path):
    accounts, _ = accounts_at(tmp_path)
    service = SubscriptionService(accounts)
    collector = RegisteredSourceCollector(service, tmp_path/'collection.sqlite3', tmp_path/'snapshots')
    service.collection_details = collector.details
    request = service.submit(A, 'Public source', '', '')['requests'][0]
    service.review(request['id'], 'awaiting_confirmation', WX, 'Confirm source')
    connected = service.confirm(A, request['id'], WX)['requests'][0]
    assert connected['monitoring']['window_start_at'] == '2026-11-03T00:00:00+08:00'
    assert connected['monitoring']['backfill_state'] == 'waiting'


def test_unknown_backfill_date_retains_retry_candidate_and_cannot_queue_paid_report(tmp_path):
    follows = Follows()
    follows.start = '2026-11-03T00:00:00+08:00'
    follows.collection_followed_at = lambda source_id: '2026-12-03T00:00:00+08:00'
    url = 'https://mp.weixin.qq.com/s/unknown000'
    collector = RegisteredSourceCollector(follows, tmp_path/'collection.sqlite3', tmp_path/'snapshots',
        fetcher=lambda u,s: html(''), discovery=lambda s: {'urls': [url], 'state': 'checked'}, clock=lambda: NOW)
    assert collector.run_once()
    store = CollectionStore(collector.database)
    assert store.count_items() == 0
    assert store.pending_reports((SOURCE.id,)) == []
    assert store.candidates(SOURCE, -1) == [url]
    assert CollectionWindow(store).last_success(SOURCE.id) is None
    assert collector.details(SOURCE.id)['backfill_state'] == 'retrying'


@pytest.mark.parametrize('paused', [False, True])
def test_preexisting_unmarked_held_history_is_not_auto_paid_when_read_window_expands(tmp_path, paused):
    import json
    from app.collection.html import article_input
    from app.importing.service import ImportService
    from app.processing import ReportCoordinator
    from test_unified_reports import Generator
    store = CollectionStore(tmp_path/'collection.sqlite3')
    prepared = article_input(html('2026-11-20'), 'https://mp.weixin.qq.com/s/held000', SOURCE)
    row = store.save_document(SOURCE, prepared['metadata']['source_url'], prepared, NOW)
    store.report_state(row['id'], 'interrupted', '仅保留原文，等待符合关注时间窗口', fingerprint=row['fingerprint'])
    store.set_meta('paid_paused', paused)
    generator = Generator()
    imports = ImportService(tmp_path/'imports', activity_generator=generator)
    coordinator = ReportCoordinator(imports, store, tmp_path, sources_provider=lambda: (SOURCE,),
        automatic_source_ids_provider=lambda: (SOURCE.id,))
    coordinator.automatic_notice_filter = lambda row: True  # Expanded public read window.
    coordinator.automatic_report_filter = lambda row: json.loads(row['metadata'])['published_date'] >= '2026-12-03'
    coordinator.scan()
    after = store.get(row['id'])
    assert after['report_id'] is None
    assert after['status'] == 'needs_review'
    assert imports.reports == {}
    assert coordinator.jobs.qsize() == 0
    assert not generator.calls
    assert 'initial_follow_backfill' not in json.loads(after['metadata'])


def test_application_factory_wires_actual_follow_day_paid_guard_for_existing_history(public_data, tmp_path):
    from app.collection.html import article_input
    from test_accounts import setup
    from test_unified_reports import Generator
    app, _ = setup(public_data, tmp_path)
    accounts = app.state.account_service
    accounts.clock = lambda: NOW.timestamp()
    with accounts.connect() as db:
        db.execute('INSERT INTO users(id,username,password_hash) VALUES(?,?,?)', (A, 'month-factory', 'unused'))
    subscriptions = app.state.subscription_service
    source = next(s for s in SOURCES if s.wechat_only)
    coordinator = app.state.report_coordinator
    generator = Generator()
    app.state.import_service.activity_generator = generator
    url = 'https://mp.weixin.qq.com/s/factory-held000'
    prepared = article_input(html('2026-11-20').replace('合成公众号', source.expected_account), url, source)
    row = coordinator.store.save_document(source, url, prepared, NOW)
    coordinator.store.report_state(row['id'], 'interrupted', '仅保留原文，等待符合关注时间窗口', fingerprint=row['fingerprint'])
    legacy_rows = []
    for suffix, status, passed, extraction in (
            ('validated', 'validated', 0, None),
            ('core', 'needs_review', 1, None),
            ('extracted', 'needs_review', 0, '{}')):
        legacy = coordinator.store.save_document(source, url+suffix, prepared, NOW)
        coordinator.store.report_state(legacy['id'], status, fingerprint=legacy['fingerprint'])
        with coordinator.store.connect() as db:
            db.execute('UPDATE notices SET core_passed=?,extraction=? WHERE id=?', (passed, extraction, legacy['id']))
        legacy_rows.append((legacy['id'], status, passed, extraction))
    subscriptions.replace_follows(A, [source.id])
    assert subscriptions.collection_start(source.id) == '2026-11-03T00:00:00+08:00'
    assert coordinator.automatic_notice_filter(coordinator.store.get(row['id'])) is True
    coordinator.scan()
    after = coordinator.store.get(row['id'])
    assert after['report_id'] is None
    assert after['processing_reason'] == 'historical_backfill_text_only'
    assert after['status'] == 'needs_review'
    for legacy_id, status, passed, extraction in legacy_rows:
        legacy = coordinator.store.get(legacy_id)
        assert (legacy['status'], legacy['core_passed'], legacy['extraction']) == (status, passed, extraction)
        assert legacy['processing_reason'] is None
        assert legacy['report_id'] is None
    assert app.state.import_service.reports == {}
    assert coordinator.jobs.qsize() == 0
    assert not generator.calls
