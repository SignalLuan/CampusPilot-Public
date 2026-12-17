"""Synthetic recall and exclusion tests; never call a model or live service."""
from types import SimpleNamespace

from app.accounts.personal import AccountPersonalService
from app.personal.matching import match_article
from test_personal_matching import profile


def test_existing_public_corpus_is_available_without_follows_and_unknown_dates():
    public = [dict(key='collected:one', title='摄影大赛', text='欢迎报名',
                   url='https://example.edu.cn/one', href='/updates/one',
                   source_ids=['public-source'], published_date=None)]
    subscriptions = SimpleNamespace(follows=lambda owner: {'source_ids': []},
                                    allows_document=lambda owner, doc: False)
    manager = AccountPersonalService(None, lambda: public, subscriptions)
    assert manager.documents_for('a' * 32) == public
    assert public[0]['published_date'] is None


def test_private_imports_remain_owner_scoped_and_preferred_over_public_aliases():
    public = dict(key='collected:one', url='https://example.edu.cn/one', title='公共文章')
    manager = AccountPersonalService(None, lambda: [public])
    manager.imported_for = lambda owner: [dict(public, key='imported:mine')] if owner == 'a' * 32 else []
    assert [d['key'] for d in manager.documents_for('a' * 32)] == ['imported:mine']
    assert [d['key'] for d in manager.documents_for('b' * 32)] == ['collected:one']


def test_accidental_private_document_in_shared_provider_is_never_matched():
    documents = [dict(key='imported:other', url='https://example.edu.cn/private'),
                 dict(key='collected:forged', url='https://example.edu.cn/forged', owner_id='b' * 32),
                 dict(key='collected:manual', url='https://example.edu.cn/manual', origin='manual')]
    manager = AccountPersonalService(None, lambda: documents)
    assert manager.documents_for('a' * 32) == []


def test_related_terms_preserve_actual_profile_and_source_proof():
    personal = profile(goals='想考研', interests='喜欢志愿活动')
    title, text = '研究生招生夏令营', '图书馆志愿者招募，欢迎报名。'
    result = match_article(personal, title, text)
    assert result['status'] == 'related'
    assert {r['field'] for r in result['reasons']} == {'goals', 'interests'}
    for reason in result['reasons']:
        assert reason['profile_excerpt'] in personal[reason['field']]
        assert reason['word'] in reason['excerpt']
        assert reason['excerpt'] in (title, text)


def test_compound_avoid_does_not_exclude_every_article_containing_one_component():
    personal = profile(interests='摄影、篮球', avoid='摄影比赛')
    assert match_article(personal, '摄影讲座', '学习构图')['status'] == 'related'
    assert match_article(personal, '篮球比赛', '欢迎报名')['status'] == 'related'
    assert match_article(personal, '摄影大赛', '欢迎报名')['status'] == 'excluded'


def test_compound_positive_topic_does_not_recommend_an_unrelated_contest():
    personal = profile(interests='想参加摄影比赛')
    assert match_article(personal, '摄影大赛', '欢迎报名')['status'] == 'related'
    assert match_article(personal, '篮球比赛', '欢迎报名')['status'] == 'undetermined'
    assert match_article(personal, '摄影讲座与英语大赛', '')['status'] == 'undetermined'


def test_compound_topic_activity_allows_only_bounded_conversational_glue():
    for glue in ('相关', '相关的', '的'):
        personal = profile(interests=f'想参加摄影{glue}比赛')
        result=match_article(personal, '摄影大赛', '欢迎报名')
        assert result['status']=='related'
        assert result['reasons'][0]['profile_excerpt'] in personal['interests']
        assert result['reasons'][0]['word']=='摄影大赛'
        assert match_article(personal, f'摄影{glue}比赛', '')['status']=='related'
        assert match_article(personal, '篮球比赛', '')['status']=='undetermined'
        assert match_article(personal, '摄影讲座与英语大赛', '')['status']=='undetermined'


def test_literal_exclusions_boundaries_negation_and_unrelated_text_remain_safe():
    assert match_article(profile(interests='AI', avoid='AI'), '校园MAIL通知', '')['status'] == 'undetermined'
    assert match_article(profile(interests='摄影'), '足球比赛', '')['status'] == 'undetermined'
    assert match_article(profile(interests='志愿活动'), '图书馆通知', '本次不招募志愿者。')['status'] == 'undetermined'
    assert match_article(profile(interests='摄影', avoid='篮球'), '篮球摄影比赛', '')['status'] == 'excluded'


def test_old_rule_cache_recomputes_without_resaving_profile_or_enabling_ai(tmp_path):
    from app.personal.service import PersonalService
    from app.personal.matching import RULE_VERSION
    documents = [dict(key='collected:one', title='志愿者招募', text='欢迎报名',
                      url='https://example.edu.cn/one', href='/updates/one')]
    service = PersonalService(tmp_path / 'profile.sqlite3', lambda: documents)
    snapshot = service.save(profile(interests='志愿活动'))
    with service.connect() as db:
        db.execute("UPDATE matches SET rules='interests-v2'")
    service.scan()
    fresh = service.get()
    assert fresh['version'] == snapshot['version']
    assert fresh['matches'][0]['status'] == 'related'
    with service.connect(readonly=True) as db:
        assert db.execute('SELECT rules FROM matches').fetchone()[0] == RULE_VERSION


def test_historical_backfill_keeps_local_matches_but_never_enqueues_paid_scores(tmp_path):
    from app.personal.service import PersonalService
    from test_direction_service import FakeScorer, article, profile as consenting_profile
    documents = [dict(article(), initial_follow_backfill=True)]
    scorer = FakeScorer()
    service = PersonalService(tmp_path / 'personal.sqlite3', lambda: documents, scorer=scorer)
    snapshot = service.save(consenting_profile(goals='Python'))
    assert snapshot['matches'][0]['status'] == 'related'
    assert all(d['score'] is not None for d in snapshot['matches'][0]['rating']['dimensions'])
    assert snapshot['matches'][0]['rating']['ai_status'] == 'unavailable'
    assert service.evaluate_pending() == 0
    assert scorer.calls == []


def test_normal_new_article_still_uses_existing_consent_and_cache(tmp_path):
    from app.personal.service import PersonalService
    from test_direction_service import FakeScorer, article, profile as consenting_profile
    scorer = FakeScorer()
    service = PersonalService(tmp_path / 'personal.sqlite3', lambda: [article()], scorer=scorer)
    service.save(consenting_profile(goals='Python'))
    assert service.evaluate_pending() == 1
    assert len(scorer.calls) == 1
    service.scan()
    assert service.evaluate_pending() == 0
    assert len(scorer.calls) == 1


def test_collected_backfill_provenance_reaches_personal_document_projection(public_data,tmp_path):
    from datetime import datetime, timezone
    from app.main import create_app
    from app.collection.config import SOURCES
    from app.collection.store import CollectionStore
    from conftest import SCHEMA_PATH
    app = create_app(catalog_path=public_data.catalog_path, data_root=public_data.data_root,
                     schema_path=SCHEMA_PATH, accounts_db_path=tmp_path / 'accounts.sqlite3',
                     auth_origin='http://127.0.0.1:3104')
    store = CollectionStore(app.state.registered_collector.database)
    store.save_document(SOURCES[0], 'https://example.edu.cn/historical',
                        {'text':'Python历史招募', 'metadata':{'original_title':'Python招募',
                         'initial_follow_backfill':True, 'published_date':'2026-11-01'}},
                        datetime.now(timezone.utc))
    documents = app.state.account_personal_service.documents_for('a' * 32)
    assert len(documents) == 1
    assert documents[0]['initial_follow_backfill'] is True


def test_preexisting_held_history_reason_prevents_paid_direction_scores(public_data,tmp_path):
    from datetime import datetime, timezone
    from app.main import create_app
    from app.collection.config import SOURCES
    from app.collection.store import CollectionStore
    from conftest import SCHEMA_PATH
    from test_direction_service import FakeScorer, profile as consenting_profile
    app=create_app(catalog_path=public_data.catalog_path,data_root=public_data.data_root,
                   schema_path=SCHEMA_PATH,accounts_db_path=tmp_path/'accounts.sqlite3',
                   auth_origin='http://127.0.0.1:3104')
    store=CollectionStore(app.state.registered_collector.database)
    row=store.save_document(SOURCES[0],'https://example.edu.cn/old-held',
                            {'text':'Python历史招募','metadata':{'original_title':'Python招募',
                             'published_date':'2026-11-01'}},datetime.now(timezone.utc))
    # Processing's actual-follow-day guard marks an existing held row without
    # rewriting old metadata or discarding its source snapshot.
    store.report_state(row['id'],'needs_review','historical_backfill_text_only')
    manager=app.state.account_personal_service
    manager.scorer=FakeScorer()
    service=manager.for_user('a'*32)
    snapshot=service.save(consenting_profile(goals='Python'))
    assert snapshot['matches'][0]['status']=='related'
    assert manager.documents_for('a'*32)[0]['initial_follow_backfill'] is True
    assert service.evaluate_pending()==0
    assert manager.scorer.calls==[]


def test_preexisting_window_held_rows_are_local_before_coordinator_scan(public_data,tmp_path):
    from datetime import datetime, timezone, timedelta
    from app.main import create_app
    from app.collection.config import SOURCES
    from app.collection.store import CollectionStore
    from conftest import SCHEMA_PATH
    from test_direction_service import FakeScorer, profile as consenting_profile
    app=create_app(catalog_path=public_data.catalog_path,data_root=public_data.data_root,
                   schema_path=SCHEMA_PATH,accounts_db_path=tmp_path/'accounts.sqlite3',
                   auth_origin='http://127.0.0.1:3104')
    owner=app.state.account_service.register('window-student','password123')['id']
    app.state.subscription_service.replace_follows(owner,[SOURCES[0].id])
    store=CollectionStore(app.state.registered_collector.database)
    now=datetime.now(timezone.utc)
    old=(now-timedelta(days=7)).date().isoformat()
    for status in ('queued','needs_review','interrupted'):
        row=store.save_document(SOURCES[0],f'https://example.edu.cn/held-{status}',
                                {'text':'Python历史招募','metadata':{'original_title':'Python招募',
                                 'published_date':old}},now)
        store.report_state(row['id'],status,'仅保留原文，等待符合关注时间窗口')
    manager=app.state.account_personal_service
    manager.scorer=FakeScorer()
    service=manager.for_user(owner)
    snapshot=service.save(consenting_profile(goals='Python'))
    assert len(snapshot['matches'])==3
    assert all(m['status']=='related' for m in snapshot['matches'])
    assert all(d['initial_follow_backfill'] is True for d in manager.documents_for(owner))
    assert service.evaluate_pending()==0
    assert manager.scorer.calls==[]


def test_existing_processed_and_normal_public_rows_keep_scoring_policy(public_data,tmp_path):
    from datetime import datetime, timezone, timedelta
    from app.main import create_app
    from app.collection.config import SOURCES
    from app.collection.store import CollectionStore
    from conftest import SCHEMA_PATH
    app=create_app(catalog_path=public_data.catalog_path,data_root=public_data.data_root,
                   schema_path=SCHEMA_PATH,accounts_db_path=tmp_path/'accounts.sqlite3',
                   auth_origin='http://127.0.0.1:3104')
    owner=app.state.account_service.register('processed-student','password123')['id']
    app.state.subscription_service.replace_follows(owner,[SOURCES[0].id])
    store=CollectionStore(app.state.registered_collector.database)
    now=datetime.now(timezone.utc)
    old=(now-timedelta(days=7)).date().isoformat()
    for kind in ('linked','legacy','normal','official'):
        row=store.save_document(SOURCES[3] if kind=='official' else SOURCES[0],
                                f'https://example.edu.cn/keep-{kind}',
                                {'text':'Python历史招募','metadata':{'original_title':'Python招募',
                                 'published_date':old}},now)
        store.report_state(row['id'],'needs_review','仅保留原文，等待符合关注时间窗口' if kind!='normal' else '预算不足，保留原文')
        with store.connect() as db:
            if kind=='linked':db.execute('UPDATE notices SET report_id=? WHERE id=?',('previous-report',row['id']))
            if kind=='legacy':db.execute('UPDATE notices SET core_passed=1 WHERE id=?',(row['id'],))
    documents=app.state.account_personal_service.documents_for(owner)
    assert len(documents)==4
    assert all(d['initial_follow_backfill'] is False for d in documents)
