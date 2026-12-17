"""Retention uses synthetic SQLite/files only; no live collector or model calls."""
import hashlib
import json
import sqlite3
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from app.collection.store import CollectionStore
from app.importing.service import ImportService
from app.processing import ReportCoordinator


NOW = datetime(2026, 11, 28, 12, tzinfo=ZoneInfo('Asia/Shanghai'))


@pytest.fixture
def env(tmp_path):
    store = CollectionStore(tmp_path / 'collection.sqlite3')
    imports = ImportService(tmp_path / 'journals')
    coordinator = ReportCoordinator(imports, store, tmp_path)
    favorites = tmp_path / 'accounts.sqlite3'
    with sqlite3.connect(favorites) as db:
        db.execute('CREATE TABLE favorites(user_id TEXT,article_key TEXT,position INTEGER)')
    db.close()
    return coordinator, favorites


def notice(env, first_seen='2026-09-01T00:00:00+08:00', *, url='https://example.sysu.edu.cn/old', status='validated', report=False, published_date='2026-09-01'):
    coordinator, _ = env
    ident = hashlib.sha256(url.encode()).hexdigest()[:32]
    fp = hashlib.sha256(url.encode()).hexdigest()
    report_id = None
    if report:
        saved = coordinator.imports.create(url, queued=True, origin='automatic', version_fingerprint=fp)
        saved.status = 'finished'
        coordinator.imports._save(saved)
        report_id = saved.id
    with coordinator.store.connect() as db:
        db.execute('INSERT INTO notices(id,url,source_id,fingerprint,status,first_seen,updated_at,report_id,metadata) VALUES(?,?,?,?,?,?,?,?,?)', (ident,url,'synthetic',fp,status,first_seen,NOW.isoformat(),report_id,json.dumps({'published_date': published_date})))
        db.execute('INSERT INTO versions(notice_id,fingerprint,status,report_id) VALUES(?,?,?,?)',(ident,fp,status,report_id))
    folder = coordinator.root / 'data/samples' / ('AUTO_' + ident + '_' + fp[:16])
    folder.mkdir(parents=True)
    (folder / 'source.txt').write_text('synthetic public text',encoding='utf-8')
    return ident, fp, folder, report_id


def service(env, **kwargs):
    from app.retention import RetentionService
    return RetentionService(*env, clock=lambda: NOW, **kwargs)


def test_preview_is_readonly_and_run_removes_disk_and_memory(env):
    ident, fp, folder, report_id = notice(env,report=True)
    coordinator, _ = env
    before = coordinator.store.path.read_bytes()
    result = service(env).preview()
    assert result['eligible'] == 1 and result['deleted'] == 0
    assert coordinator.store.path.read_bytes() == before
    assert folder.exists() and coordinator.imports.get(report_id)
    result = service(env).run_once()
    assert result['deleted'] == 1 and result['reports_deleted'] == 1
    assert coordinator.store.get(ident) is None
    assert not folder.exists()
    assert not (coordinator.imports.root / (report_id + '.json')).exists()
    assert coordinator.imports.get(report_id) is None
    assert report_id not in coordinator.imports._sizes
    with coordinator.store.connect() as db:
        assert tuple(db.execute('SELECT id,url,fingerprint,first_seen FROM retention_tombstones').fetchone()) == (ident,'https://example.sysu.edu.cn/old',fp,'2026-09-01T00:00:00+08:00')
    assert service(env).run_once()['deleted'] == 0


@pytest.mark.parametrize('published_date,eligible', [
    ('2026-09-27',1), ('2026-09-28',1), ('2026-09-29',0),
    ('2026-11-28',0), ('2026-12-01',0), (None,0), ('',0),
    ('bad date',0), ('2026-02-30',0), ('2026-9-01',0),
    ('2026-09-01T00:00:00+08:00',0), (20260901,0),
])
def test_publication_date_controls_retention_cutoff(env, published_date, eligible):
    notice(env,published_date=published_date)
    assert service(env).preview()['eligible'] == eligible


def test_old_publication_is_deleted_even_when_freshly_collected(env):
    ident, _, folder, _ = notice(env,NOW.isoformat(),published_date='2026-09-28')
    assert service(env).preview()['eligible'] == 1
    assert service(env).run_once()['deleted'] == 1
    assert env[0].store.get(ident) is None and not folder.exists()


def test_recent_publication_survives_old_ingestion(env):
    ident, _, folder, _ = notice(env,published_date='2026-11-01')
    result = service(env).run_once()
    assert result['enabled'] and result['deleted'] == 0
    assert env[0].store.get(ident) and folder.exists()


@pytest.mark.parametrize('metadata', [None, '', '{bad json', '[]', 'null', '{}',
                                     '{"published_at":"2026-09-01"}'])
def test_unknown_or_malformed_publication_metadata_is_retained(env, metadata):
    ident, _, folder, _ = notice(env)
    with env[0].store.connect() as db:
        db.execute('UPDATE notices SET metadata=? WHERE id=?',(metadata,ident))
    result = service(env).run_once()
    assert result['enabled'] and result['deleted'] == 0
    assert env[0].store.get(ident) and folder.exists()


@pytest.mark.parametrize('first_seen', ['bad timestamp', '2026-01-01'])
def test_invalid_ingestion_routing_remains_protected(env, first_seen):
    notice(env,first_seen)
    assert service(env).preview()['eligible'] == 0


@pytest.mark.parametrize('now,published_date,eligible,cutoff', [
    ('2026-04-30T12:00:00+08:00','2026-02-28',1,'2026-02-28'),
    ('2026-04-30T12:00:00+08:00','2026-03-01',0,'2026-02-28'),
    ('2028-04-30T12:00:00+08:00','2028-02-29',1,'2028-02-29'),
    ('2027-01-30T16:30:00+00:00','2026-11-30',1,'2026-11-30'),
    ('2027-01-30T16:30:00+00:00','2026-12-01',0,'2026-11-30'),
])
def test_calendar_publication_cutoff_clamps_month_end_in_shanghai(env, now, published_date, eligible, cutoff):
    from app.retention import RetentionService
    notice(env,'2026-01-01T00:00:00+08:00',published_date=published_date)
    subject = RetentionService(*env,clock=lambda: datetime.fromisoformat(now))
    result = subject.preview()
    assert result['eligible'] == eligible
    assert result['cutoff'].startswith(cutoff)


@pytest.mark.parametrize('alias', ['notice', 'reference', 'url'])
def test_favorite_by_any_account_and_alias_protects(env, alias):
    ident, _, folder, _ = notice(env,NOW.isoformat())
    key = {'notice':'notice-' + ident,'reference':'reference-7','url':'https://example.sysu.edu.cn/old'}[alias]
    with sqlite3.connect(env[1]) as db:
        db.execute('INSERT INTO favorites VALUES(?,?,?)',('another-account',key,0))
    result = service(env,aliases_provider=lambda: {'https://example.sysu.edu.cn/old': {'reference-7'}}).run_once()
    assert result['deleted'] == 0 and result['protected'] == 1
    assert folder.exists()


@pytest.mark.parametrize('alias_url', ['http://example.sysu.edu.cn/old/', 'https://example.sysu.edu.cn:443/old#section'])
def test_reference_alias_matches_frontend_article_identity(env,alias_url):
    ident, _, folder, _ = notice(env)
    with sqlite3.connect(env[1]) as db:
        db.execute('INSERT INTO favorites VALUES(?,?,0)',('another-account','reference-1'))
    subject = service(env,aliases_provider=lambda: {alias_url:{'reference-1'}})
    assert subject.run_once()['protected'] == 1
    assert env[0].store.get(ident) and folder.exists()


@pytest.mark.parametrize('busy_kind',['pending','current','active','report','attempt','notice'])
def test_busy_work_is_preserved(env,busy_kind):
    ident, _, folder, rid = notice(env,report=True)
    coordinator, _ = env
    if busy_kind == 'pending': coordinator.pending.add(rid)
    elif busy_kind == 'current': coordinator.current = rid
    elif busy_kind == 'active': coordinator.imports.active.add(rid)
    elif busy_kind == 'report': coordinator.imports.reports[rid].status = 'queued'
    elif busy_kind == 'notice':
        with coordinator.store.connect() as db: db.execute("UPDATE notices SET status='extracting'")
    else:
        with coordinator.store.connect() as db: db.execute("INSERT INTO attempts(notice_id,status) VALUES(?,'extracting')",(ident,))
    result = service(env).run_once()
    assert result['deleted'] == 0 and result['busy'] == 1
    assert folder.exists()


def test_missing_or_invalid_favorites_fails_closed(env):
    ident, _, folder, _ = notice(env)
    coordinator, favorites = env
    favorites.unlink()
    assert service(env).run_once()['enabled'] is False
    assert not favorites.exists()
    favorites.write_text('invalid sqlite',encoding='utf-8')
    assert service(env).preview()['enabled'] is False
    from app.retention import RetentionService
    assert RetentionService(coordinator,None).run_once()['enabled'] is False
    assert coordinator.store.get(ident) and folder.exists()


def test_shared_report_link_preserves_both_notices(env):
    ident, _, folder, rid = notice(env,report=True)
    other, _, _, _ = notice(env,'2026-11-01T00:00:00+08:00',url='https://example.sysu.edu.cn/new',published_date='2026-11-01')
    with env[0].store.connect() as db:
        db.execute('UPDATE versions SET report_id=? WHERE notice_id=?',(rid,other))
    assert service(env).run_once()['deleted'] == 0
    assert folder.exists() and env[0].store.get(ident)


def test_attempt_spend_ledger_is_preserved(env):
    ident, _, _, _ = notice(env)
    with env[0].store.connect() as db:
        db.execute("INSERT INTO attempts(notice_id,status,budget_day,run_directory) VALUES(?,'validated','2026-09-01','untrusted-path')",(ident,))
    assert service(env).run_once()['deleted'] == 1
    with env[0].store.connect() as db:
        assert db.execute('SELECT count(*) FROM attempts').fetchone()[0] == 1


def test_symlink_snapshot_is_rejected(env,tmp_path):
    ident, _, folder, _ = notice(env)
    (folder / 'source.txt').unlink()
    outside = tmp_path / 'outside'
    outside.write_text('keep',encoding='utf-8')
    try: (folder / 'linked.txt').symlink_to(outside)
    except OSError: pytest.skip('Windows does not grant symbolic-link privilege')
    result = service(env).run_once()
    assert result['unsafe'] == 1 and result['deleted'] == 0
    assert outside.read_text(encoding='utf-8') == 'keep'
    assert env[0].store.get(ident)


def test_invalid_identifier_cannot_escape_root(env):
    notice(env)
    with env[0].store.connect() as db:
        db.execute("UPDATE versions SET notice_id='../escape'")
        db.execute("UPDATE notices SET id='../escape'")
    result = service(env).run_once()
    assert result['unsafe'] == 1 and result['deleted'] == 0


def test_dynamic_snapshot_root_is_used(env,tmp_path):
    ident, fp, folder, _ = notice(env)
    dynamic = tmp_path / 'dynamic'
    target = dynamic / 'data/samples' / folder.name
    target.parent.mkdir(parents=True)
    folder.rename(target)
    env[0].snapshot_root_provider = lambda row: dynamic
    assert service(env).run_once()['deleted'] == 1
    assert not target.exists()


def test_protected_before_preserves_legacy_browser_favorites(env):
    ident, _, _, _ = notice(env)
    assert service(env).ensure_schema()['enabled'] is True
    with env[0].store.connect() as db:
        db.execute('UPDATE notices SET first_seen=? WHERE id=?',(NOW.isoformat(),ident))
    result = service(env,protected_before=datetime(2026,10,1,tzinfo=NOW.tzinfo)).run_once()
    assert result['protected'] == 1 and result['deleted'] == 0
    assert env[0].store.get(ident)


def test_reference_alias_normalizes_host_fragment_and_trailing_slash(env):
    ident, _, _, _ = notice(env,url='https://Example.SYSU.edu.cn/old/?a=1#section')
    with sqlite3.connect(env[1]) as db:
        db.execute('INSERT INTO favorites VALUES(?,?,?)',('other','ref-equivalent',0))
    result = service(env,aliases_provider=lambda: {'https://example.sysu.edu.cn/old?a=1': {'ref-equivalent'}}).run_once()
    assert result['protected'] == 1 and env[0].store.get(ident)


def test_schema_and_triggers_block_legacy_recrawl_and_reject_retired_favorites(env):
    ident, fp, _, _ = notice(env)
    assert service(env).run_once()['deleted'] == 1
    with env[0].store.connect() as db:
        db.execute('INSERT INTO notices(id,url,fingerprint) VALUES(?,?,?)',(ident,'https://example.sysu.edu.cn/old',fp))
        db.execute('INSERT INTO versions(notice_id,fingerprint) VALUES(?,?)',(ident,fp))
        db.execute('INSERT INTO candidates(url) VALUES(?)',('https://example.sysu.edu.cn/old',))
        db.execute('INSERT INTO account_candidates(url,source_id) VALUES(?,?)',('https://example.sysu.edu.cn/old','legacy'))
        for table in ('notices','versions','candidates','account_candidates'):
            assert db.execute('SELECT count(*) FROM ' + table).fetchone()[0] == 0
    with sqlite3.connect(env[1]) as db:
        assert db.execute('SELECT notice_id FROM retention_removed_articles').fetchone()[0] == ident


def test_explicit_schema_is_idempotent_even_without_eligible_rows(env):
    notice(env,'2026-11-01T00:00:00+08:00')
    assert service(env).ensure_schema()['enabled'] is True
    assert service(env).ensure_schema()['enabled'] is True
    with env[0].store.connect() as db:
        assert db.execute("SELECT count(*) FROM sqlite_master WHERE type='trigger' AND name LIKE 'retention_%'").fetchone()[0] >= 4


def test_late_legacy_snapshot_is_removed_on_following_run(env):
    _, _, folder, _ = notice(env)
    assert service(env).run_once()['deleted'] == 1
    folder.mkdir()
    (folder / 'source.txt').write_text('in-flight legacy fetch',encoding='utf-8')
    result = service(env).run_once()
    assert result['deleted'] == 0 and result['files_deleted'] == 1
    assert not folder.exists()


def test_late_changed_legacy_version_is_removed_without_touching_other_notices(env):
    ident, _, folder, _ = notice(env)
    assert service(env).run_once()['deleted'] == 1
    changed = folder.with_name('AUTO_'+ident+'_'+'f'*16)
    changed.mkdir()
    (changed/'source.txt').write_text('in-flight changed text',encoding='utf-8')
    unrelated = folder.with_name('AUTO_'+'d'*32+'_'+'f'*16)
    unrelated.mkdir()
    (unrelated/'source.txt').write_text('other notice',encoding='utf-8')
    result = service(env).run_once()
    assert result['files_deleted'] == 1
    assert not changed.exists() and unrelated.exists()


def test_first_ingestion_survives_legacy_timestamp_rewrite(env):
    ident, _, _, _ = notice(env)
    assert service(env).ensure_schema()['enabled'] is True
    with env[0].store.connect() as db:
        db.execute('UPDATE notices SET first_seen=? WHERE id=?',(NOW.isoformat(),ident))
    assert service(env).preview()['eligible'] == 1
    assert service(env).run_once()['deleted'] == 1
    with env[0].store.connect() as db:
        assert db.execute('SELECT first_seen FROM retention_tombstones').fetchone()[0] == '2026-09-01T00:00:00+08:00'


def test_unlinked_manual_journal_is_not_deleted(env):
    _, _, _, linked = notice(env,report=True)
    manual = env[0].imports.create('https://example.sysu.edu.cn/old',queued=True)
    manual.status = 'finished'
    env[0].imports._save(manual)
    assert service(env).run_once()['deleted'] == 1
    assert env[0].imports.get(linked) is None
    assert env[0].imports.get(manual.id)
    assert (env[0].imports.root / (manual.id + '.json')).exists()


def test_favorites_writer_is_locked_during_final_recheck(env):
    notice(env)
    calls = []

    def aliases():
        db = sqlite3.connect(env[1],timeout=0)
        try:
            with pytest.raises(sqlite3.OperationalError,match='locked'):
                db.execute('INSERT INTO favorites VALUES(?,?,?)',('race','notice-race',0))
            calls.append('locked')
        finally:
            db.close()
        return {}

    assert service(env,aliases_provider=aliases).run_once()['deleted'] == 1
    assert len(calls) >= 2


def test_stage_failure_restores_original_snapshot_and_journal(env,monkeypatch):
    ident, _, folder, rid = notice(env,report=True)
    rename = Path.rename

    def failing_rename(path,target):
        if path.name == rid + '.json':
            raise OSError('synthetic interrupted staging')
        return rename(path,target)

    monkeypatch.setattr(Path,'rename',failing_rename)
    result = service(env).run_once()
    assert result['enabled'] is False and result['deleted'] == 0
    assert env[0].store.get(ident) and folder.exists()
    assert env[0].imports.get(rid)
    assert (env[0].imports.root / (rid + '.json')).exists()
    with env[0].store.connect() as db:
        assert db.execute('SELECT count(*) FROM retention_tombstones').fetchone()[0] == 0


def test_prepared_crash_restart_restores_favorited_report_cache(env):
    import json
    ident, _, _, rid = notice(env,report=True)
    subject = service(env)
    assert subject.ensure_schema()['enabled']
    token = 'c'*32
    with subject._connect(write=True) as db:
        item = subject._plan(db,dict(scanned=0,eligible=0,protected=0,busy=0,invalid=0,unsafe=0),subject._cutoff())[0]
        db.execute('INSERT INTO retention_operations VALUES(?,?,?)',(token,json.dumps(item),'prepared'))
    for entry in item['paths']:
        path = Path(entry)
        if path.exists():path.rename(path.with_name('.retention-'+token+'-'+path.name))
    with sqlite3.connect(env[1]) as db:
        db.execute('INSERT INTO favorites VALUES(?,?,0)',('another-account','notice-'+ident))
    fresh_imports = ImportService(env[0].imports.root,recover_running=False)
    assert fresh_imports.get(rid) is None
    fresh = ReportCoordinator(fresh_imports,env[0].store,env[0].root)
    result = service((fresh,env[1])).run_once()
    assert result['enabled'] and result['deleted'] == 0 and result['protected'] == 1
    assert fresh.imports.get(rid) is not None
    assert rid in fresh.imports._sizes
    assert fresh.store.get(ident)['report_id'] == rid


def test_committed_stage_is_recovered_after_purge_failure(env,monkeypatch):
    ident, _, folder, rid = notice(env,report=True)
    from app import retention
    purge = retention._purge

    def unavailable(path):
        raise OSError('synthetic file lock')

    monkeypatch.setattr(retention,'_purge',unavailable)
    result = service(env).run_once()
    assert result['deleted'] == 1 and result['enabled'] is False
    assert env[0].store.get(ident) is None
    assert env[0].imports.get(rid) is None
    monkeypatch.setattr(retention,'_purge',purge)
    assert service(env).run_once()['enabled'] is True
    assert not folder.exists()
    assert not list(folder.parent.glob('.retention-*'))
    assert not list(env[0].imports.root.glob('.retention-*'))


def test_retired_snapshot_routing_does_not_retain_deleted_content(env):
    ident, _, _, _ = notice(env)
    with env[0].store.connect() as db:
        db.execute('UPDATE notices SET source_text=?,metadata=?,extraction=? WHERE id=?',('deleted synthetic article text',json.dumps({'published_date':'2026-09-01','private':'private metadata'}),'large extraction',ident))
    assert service(env).run_once()['deleted'] == 1
    with env[0].store.connect() as db:
        payload = db.execute('SELECT payload FROM retention_retired_snapshots').fetchone()[0]
        assert 'deleted synthetic article text' not in payload
        assert 'private metadata' not in payload
        assert 'large extraction' not in payload


def test_journal_directory_is_rejected(env):
    ident, _, folder, rid = notice(env,report=True)
    journal = env[0].imports.root / (rid + '.json')
    journal.unlink()
    journal.mkdir()
    (journal / 'unrelated.txt').write_text('keep',encoding='utf-8')
    result = service(env).run_once()
    assert result['deleted'] == 0 and result['unsafe'] == 1
    assert folder.exists() and env[0].store.get(ident)


def test_readonly_preview_does_not_initialize_lazy_collection_database(env,tmp_path):
    from app.retention import RetentionService
    imports = ImportService(tmp_path / 'missing-journals')
    coordinator = ReportCoordinator(imports,None,tmp_path / 'missing-root')
    assert RetentionService(coordinator,env[1]).preview()['enabled'] is False
    assert coordinator._store is None
    assert not coordinator.database.exists()
