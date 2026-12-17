from datetime import datetime, timezone

import pytest

from app.accounts.personal import AccountPersonalService
from app.accounts.service import AccountService
from app.subscriptions.service import SubscriptionService


SOURCE = 'college-sysu-sges'
OTHER = 'college-sysu-ise'
A = 'a' * 32
B = 'b' * 32


def setup_accounts(tmp_path):
    current = [datetime(2026, 12, 1, 16, 30, tzinfo=timezone.utc).timestamp()]
    accounts = AccountService(tmp_path / 'accounts.sqlite3', clock=lambda: current[0])
    with accounts.connect() as db:
        db.executemany('INSERT INTO users(id,username,password_hash) VALUES(?,?,?)',
                       [(A, 'alice', 'unused'), (B, 'bob', 'unused')])
    return accounts, current


def doc(published='2026-12-02', sources=None, key='collected:one'):
    return {'key': key, 'url': 'https://example.edu.cn/article/one',
            'source_ids': [SOURCE] if sources is None else sources,
            'published_date': published}


def test_first_follow_starts_at_shanghai_day_start_and_survives_recreation(tmp_path):
    accounts, current = setup_accounts(tmp_path)
    service = SubscriptionService(accounts)
    assert service.collection_start(SOURCE) is None
    initial = service.replace_follows(A, [SOURCE])
    assert service.collection_start(SOURCE) == '2026-12-02T00:00:00+08:00'
    current[0] += 3 * 86400
    recreated = SubscriptionService(accounts)
    assert recreated.replace_follows(A, [SOURCE, SOURCE]) == initial
    assert recreated.collection_start(SOURCE) == '2026-12-02T00:00:00+08:00'


def test_existing_follows_migrate_once_without_resetting_on_login(tmp_path):
    accounts, current = setup_accounts(tmp_path)
    user = accounts.register('login-student', 'abc123')
    with accounts.connect() as db:
        db.execute('CREATE TABLE follows(user_id TEXT NOT NULL, source_id TEXT NOT NULL, PRIMARY KEY(user_id, source_id))')
        db.execute('INSERT INTO follows VALUES(?,?)', (user['id'], SOURCE))
    service = SubscriptionService(accounts)
    assert service.collection_start(SOURCE) == '2026-12-02T00:00:00+08:00'
    current[0] += 86400
    accounts.login('login-student', 'abc123')
    recreated = SubscriptionService(accounts)
    assert recreated.collection_start(SOURCE) == '2026-12-02T00:00:00+08:00'
    assert not recreated.allows_document(user['id'], doc('2026-12-01'))


def test_follow_updates_keep_old_start_and_new_sources_get_their_own_day(tmp_path):
    accounts, current = setup_accounts(tmp_path)
    service = SubscriptionService(accounts)
    service.replace_follows(A, [SOURCE])
    current[0] += 86400
    service.replace_follows(A, [OTHER, SOURCE])
    assert service.collection_start(SOURCE) == '2026-12-02T00:00:00+08:00'
    assert service.collection_start(OTHER) == '2026-12-03T00:00:00+08:00'
    assert not service.allows_document(A, doc('2026-12-02', [OTHER]))
    assert service.allows_document(A, doc('2026-12-02', [SOURCE, OTHER]))


def test_shared_start_uses_only_active_follows_and_refollow_preserves_first_start(tmp_path):
    accounts, current = setup_accounts(tmp_path)
    service = SubscriptionService(accounts)
    service.replace_follows(A, [SOURCE])
    current[0] += 86400
    service.replace_follows(B, [SOURCE])
    assert service.collection_start(SOURCE) == '2026-12-02T00:00:00+08:00'
    assert not service.allows_document(B, doc('2026-12-02'))
    service.replace_follows(A, [])
    assert service.collection_start(SOURCE) == '2026-12-03T00:00:00+08:00'
    assert not service.allows_document(A, doc('2026-12-03'))
    service.replace_follows(B, [])
    assert service.collection_start(SOURCE) is None
    current[0] += 86400
    service.replace_follows(A, [SOURCE])
    assert service.collection_start(SOURCE) == '2026-12-02T00:00:00+08:00'


@pytest.mark.parametrize('published', [None, '', 'unknown', '2026-02-30', '2026-12-01', '2026-12-2', '2026-12-02T01:00:00+08:00'])
def test_collected_documents_require_valid_in_window_publication(tmp_path, published):
    accounts, _ = setup_accounts(tmp_path)
    service = SubscriptionService(accounts)
    service.replace_follows(A, [SOURCE])
    assert not service.allows_document(A, doc(published))


def test_missing_publication_is_excluded_but_reference_documents_keep_existing_behavior(tmp_path):
    accounts, _ = setup_accounts(tmp_path)
    service = SubscriptionService(accounts)
    service.replace_follows(A, [SOURCE])
    missing = doc()
    del missing['published_date']
    assert not service.allows_document(A, missing)
    assert service.allows_document(A, {**missing, 'key': 'reference:one'})
    assert service.allows_document(A, doc())
    assert not service.allows_document(B, doc())
    for sources in ([], [OTHER], SOURCE, None, [None], [SOURCE, {}]):
        assert not service.allows_document(A, {**doc(), 'source_ids': sources})


def test_recommendations_use_readable_public_corpus_independent_of_follow_window(tmp_path):
    accounts, current = setup_accounts(tmp_path)
    service = SubscriptionService(accounts)
    service.replace_follows(A, [SOURCE])
    current[0] += 86400
    service.replace_follows(B, [SOURCE])
    shared = [doc('2026-12-02'), {**doc('2026-12-03'), 'url': 'https://example.edu.cn/article/two'},
              {**doc(None), 'url': 'https://example.edu.cn/article/unknown'}]
    manager = AccountPersonalService(accounts, lambda: shared, service)
    assert [item['published_date'] for item in manager.documents_for(A)] == ['2026-12-02', '2026-12-03', None]
    assert [item['published_date'] for item in manager.documents_for(B)] == ['2026-12-02', '2026-12-03', None]
    assert len(shared) == 3
