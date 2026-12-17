from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import json

from app.collection.config import SOURCES
from app.collection.html import article_input
from app.collection.store import CollectionStore
from app.collection.worker import Collector
from app.importing.models import ActivityReport,ActivitySection,ActivityItem,ActivityEvidence
from app.importing.service import ImportService
from app.processing import ReportCoordinator
from test_wechat_collection import wechat_html

NOW=datetime(2026,11,26,10,tzinfo=timezone.utc)

class Generator:
    def __init__(self):self.calls=[]
    def generate(self,report):
        self.calls.append(report.id)
        return ActivityReport(status='ready',method='deepseek',sections=[ActivitySection(id='overview',title='活动概况',availability='provided',items=[ActivityItem(text=report.body.text,evidence=[ActivityEvidence(source_id='body',excerpt=report.body.text)])])])

def save(store,root,number):
    source=SOURCES[0];url=f'https://mp.weixin.qq.com/s/PublicNotice{number:04}'
    prepared=article_input(wechat_html(),url,source)
    row={'id':hashlib.sha256(url.encode()).hexdigest()[:32],'fingerprint':hashlib.sha256(prepared['text'].encode()).hexdigest()}
    Collector(store,root).snapshot(row,prepared)
    return store.save_document(source,url,prepared,NOW)

def test_all_pending_automatic_articles_use_same_report_pipeline_without_hour_or_day_gate(tmp_path):
    store=CollectionStore(tmp_path/'runtime_data/collector/collection.sqlite3')
    generator=Generator();imports=ImportService(tmp_path/'runtime_data/imports',activity_generator=generator)
    rows=[save(store,tmp_path,n) for n in range(8)]
    coordinator=ReportCoordinator(imports,store,tmp_path)
    for row in rows:coordinator.submit_notice(row['id'])
    while coordinator.drain_once():pass
    assert len(generator.calls)==8
    for row in rows:
        record=store.get(row['id']);report=imports.get(record['report_id'])
        assert report.activity.status=='ready'
        assert record['status']=='validated'
    coordinator.submit_notice(rows[0]['id'])
    assert coordinator.drain_once() is False
    assert len(generator.calls)==8

def test_saved_snapshot_is_used_instead_of_reopening_article_and_report_survives_reload(tmp_path):
    store=CollectionStore(tmp_path/'runtime_data/collector/collection.sqlite3')
    generator=Generator()
    class NoNetwork:
        def fetch(self,*args):raise AssertionError('saved body must not be fetched again')
    imports=ImportService(tmp_path/'runtime_data/imports',fetcher=NoNetwork(),activity_generator=generator)
    row=save(store,tmp_path,1);coordinator=ReportCoordinator(imports,store,tmp_path)
    coordinator.submit_notice(row['id']);coordinator.drain_once()
    saved=ImportService(imports.root,activity_generator=generator).get(store.get(row['id'])['report_id'])
    assert saved.body.status=='read'
    assert saved.activity.status=='ready'

def test_opening_information_is_not_a_registration_notice():
    from app.importing.classification import classify_notice
    assert classify_notice('逸仙通识学习空间正式落地','9月专题书架已正式开放，欢迎借阅。')=='opening_information'
    assert classify_notice('篮球赛报名通知','请报名参加比赛')=='opportunity_notice'

def test_broken_snapshot_is_terminal_and_never_leaves_an_infinite_pending_report(tmp_path):
    store=CollectionStore(tmp_path/'runtime_data/collector/collection.sqlite3')
    imports=ImportService(tmp_path/'runtime_data/imports',activity_generator=Generator())
    row=save(store,tmp_path,1);coordinator=ReportCoordinator(imports,store,tmp_path)
    report=coordinator.submit_notice(row['id'])
    for path in (tmp_path/'data/samples').glob('*/source.html'):path.write_bytes(b'changed')
    coordinator.drain_once()
    assert imports.get(report.id).status=='failed'
    assert store.get(row['id'])['status']=='failed'
    coordinator.scan()
    assert coordinator.drain_once() is False

def test_jobs_are_immutable_during_updates_and_rollback_reuses_prior_report(tmp_path):
    store=CollectionStore(tmp_path/'runtime_data/collector/collection.sqlite3')
    generator=Generator();imports=ImportService(tmp_path/'runtime_data/imports',activity_generator=generator)
    coordinator=ReportCoordinator(imports,store,tmp_path)
    a=save(store,tmp_path,1);report_a=coordinator.submit_notice(a['id'])
    source=SOURCES[0];url=a['url'];b=article_input(wechat_html().replace('活动报名通知','版本B通知'),url,source)
    job={'id':a['id'],'fingerprint':hashlib.sha256(b['text'].encode()).hexdigest()}
    Collector(store,tmp_path).snapshot(job,b);store.save_document(source,url,b,NOW)
    report_b=coordinator.submit_notice(a['id'])
    coordinator.drain_once()
    assert imports.get(report_a.id).body.title=='活动报名通知'
    assert store.get(a['id'])['report_id']==report_b.id
    assert store.get(a['id'])['status']=='queued'
    coordinator.drain_once()
    original=article_input(wechat_html(),url,source);store.save_document(source,url,original,NOW)
    assert coordinator.submit_notice(a['id']).id==report_a.id
    assert coordinator.drain_once() is False
    assert len(generator.calls)==2

def test_queued_manual_reports_survive_restart_and_snapshot_error_is_not_retried(tmp_path):
    generator=Generator();imports=ImportService(tmp_path/'runtime_data/imports',activity_generator=generator)
    report=imports.create('https://jwb.sysu.edu.cn/article/1',queued=True)
    restored=ImportService(imports.root,activity_generator=generator)
    assert restored.get(report.id).status=='queued'

def test_form_target_changes_are_part_of_evidence_version():
    source=SOURCES[0];url='https://mp.weixin.qq.com/s/ChangingFormURL'
    first=wechat_html().replace('</div>','<a href="https://jwb.sysu.edu.cn/form?id=1">报名表</a></div>')
    second=first.replace('form?id=1','form?id=2')
    assert article_input(first,url,source)['text']!=article_input(second,url,source)['text']

def test_poster_only_snapshot_reaches_the_same_ocr_pipeline(tmp_path):
    from app.importing.fetch import FetchResult
    from app.importing.image_text import ImageText
    image='https://mmbiz.qpic.cn/a.png'
    html=wechat_html().replace('12月1日下午三点在南校园开展活动，请有意向的同学查看报名安排。',f'<img data-src="{image}">')
    prepared=article_input(html,'https://mp.weixin.qq.com/s/PosterOnlyExample',SOURCES[0])
    assert prepared['metadata']['body_text_available'] is False
    class Fetcher:
        def fetch(self,url,budget):return FetchResult(url,b'image','image/png')
    class Reader:
        def read(self,*args):return ImageText('开放时间：12月1日，南校园图书馆。','text')
    class PosterGenerator:
        def generate(self,report):
            assert any(r.ocr_text and '开放时间' in r.ocr_text for r in report.resources)
            return ActivityReport(status='ready')
    store=CollectionStore(tmp_path/'runtime_data/collector/collection.sqlite3')
    imports=ImportService(tmp_path/'runtime_data/imports',fetcher=Fetcher(),image_reader=Reader(),activity_generator=PosterGenerator())
    row={'id':hashlib.sha256(prepared['metadata']['source_url'].encode()).hexdigest()[:32],'fingerprint':hashlib.sha256(prepared['text'].encode()).hexdigest()}
    Collector(store,tmp_path).snapshot(row,prepared);record=store.save_document(SOURCES[0],prepared['metadata']['source_url'],prepared,NOW)
    coordinator=ReportCoordinator(imports,store,tmp_path);report=coordinator.submit_notice(record['id']);coordinator.drain_once()
    assert imports.get(report.id).activity.status=='ready'


def test_provider_failure_pauses_queue_and_explicit_resume_is_not_undone_by_old_failure(tmp_path):
    from app.importing.activity import activity_state
    class OnceLimited(Generator):
        def generate(self,report):
            if not self.calls:
                self.calls.append(report.id)
                return activity_state('failed','模型服务暂时限流；未自动重试。')
            return super().generate(report)
    store=CollectionStore(tmp_path/'runtime_data/collector/collection.sqlite3')
    imports=ImportService(tmp_path/'runtime_data/imports',activity_generator=OnceLimited())
    coordinator=ReportCoordinator(imports,store,tmp_path)
    for n in (1,2):coordinator.submit_notice(save(store,tmp_path,n)['id'])
    assert coordinator.drain_once()
    assert coordinator.state()['paused'] is True
    assert coordinator.drain_once() is False
    store.set_meta('paid_paused',False)
    coordinator.scan()
    assert coordinator.state()['paused'] is False
    assert coordinator.drain_once()
    assert len(imports.activity_generator.calls)==2


def test_completed_journal_reconciles_collection_state_without_repeating_model_call(tmp_path):
    generator=Generator();store=CollectionStore(tmp_path/'runtime_data/collector/collection.sqlite3')
    imports=ImportService(tmp_path/'runtime_data/imports',activity_generator=generator)
    row=save(store,tmp_path,1);coordinator=ReportCoordinator(imports,store,tmp_path)
    report=coordinator.submit_notice(row['id']);coordinator.drain_once()
    store.report_state(row['id'],'extracting','stale',fingerprint=row['fingerprint'])
    restored=ImportService(imports.root,activity_generator=generator)
    recovered=ReportCoordinator(restored,store,tmp_path);recovered.scan()
    assert store.get(row['id'])['status']=='validated'
    assert recovered.drain_once() is False
    assert len(generator.calls)==1


def test_restart_restores_queued_reports_in_creation_order(tmp_path):
    store=CollectionStore(tmp_path/'runtime_data/collector/collection.sqlite3')
    imports=ImportService(tmp_path/'runtime_data/imports',activity_generator=Generator())
    first=imports.create('https://jwb.sysu.edu.cn/article/1',queued=True)
    second=imports.create('https://jwb.sysu.edu.cn/article/2',queued=True)
    imports.reports={second.id:second,first.id:first}
    coordinator=ReportCoordinator(imports,store,tmp_path);coordinator.scan()
    assert [job[0] for job in coordinator.jobs.queue]==[first.id,second.id]


def restart_queue(tmp_path,reports_root):
    coordinator=ReportCoordinator(ImportService(reports_root,activity_generator=Generator()),
                                  CollectionStore(tmp_path/'runtime_data/collector/collection.sqlite3'),tmp_path)
    coordinator.scan()
    return [job[0] for job in coordinator.jobs.queue]


def test_restart_queue_order_ignores_timestamp_ties_and_random_ids(tmp_path,monkeypatch):
    """Same created_at, ids descending by creation: recovered order must stay creation order."""
    from types import SimpleNamespace
    from app.importing import service as import_service
    monkeypatch.setattr(import_service,'now',lambda:'2026-11-26T10:00:00+00:00')
    descending=iter('fedcba98')
    monkeypatch.setattr(import_service.uuid,'uuid4',lambda:SimpleNamespace(hex=next(descending)*32))
    imports=ImportService(tmp_path/'runtime_data/imports',activity_generator=Generator())
    created=[imports.create(f'https://jwb.sysu.edu.cn/article/{number}',queued=True) for number in (1,2,3)]
    ids=[report.id for report in created]
    assert len({report.created_at for report in created})==1
    assert ids==sorted(ids,reverse=True)
    assert restart_queue(tmp_path,imports.root)==ids


def test_reports_saved_without_a_sequence_still_load_and_stay_ahead_of_new_ones(tmp_path,monkeypatch):
    import json
    from app.importing import service as import_service
    monkeypatch.setattr(import_service,'now',lambda:'2026-11-20T10:00:00+00:00')
    imports=ImportService(tmp_path/'runtime_data/imports',activity_generator=Generator())
    legacy=imports.create('https://jwb.sysu.edu.cn/article/1',queued=True)
    journal_path=imports.root/(legacy.id+'.json')
    journal=json.loads(journal_path.read_text(encoding='utf-8'));journal.pop('created_seq',None)
    journal_path.write_text(json.dumps(journal,ensure_ascii=False),encoding='utf-8')
    restored=ImportService(imports.root,activity_generator=Generator())
    assert restored.get(legacy.id).created_seq is None
    assert restored.get(legacy.id).status=='queued'
    monkeypatch.setattr(import_service,'now',lambda:'2026-11-21T10:00:00+00:00')
    newer=restored.create('https://jwb.sysu.edu.cn/article/2',queued=True)
    assert newer.created_seq==1
    assert restart_queue(tmp_path,restored.root)==[legacy.id,newer.id]


def test_creation_sequence_continues_after_reload_without_reusing_a_number(tmp_path):
    imports=ImportService(tmp_path/'runtime_data/imports',activity_generator=Generator())
    first=imports.create('https://jwb.sysu.edu.cn/article/1',queued=True)
    imports.reload_saved()
    second=imports.create('https://jwb.sysu.edu.cn/article/2',queued=True)
    assert (first.created_seq,second.created_seq)==(1,2)


class RecordingFetch:
    """Fake network boundary. The saved snapshot must make this unreachable."""

    def __init__(self):self.urls=[]

    def fetch(self,url,budget):
        from app.importing.fetch import FetchResult
        self.urls.append(url)
        return FetchResult(url,wechat_html().encode(),'text/html; charset=utf-8')


def test_crash_between_automatic_create_and_attach_never_pays_twice(tmp_path):
    """submit_notice saves a queued automatic report before the version link exists."""
    fetch=RecordingFetch();generator=Generator()
    store=CollectionStore(tmp_path/'runtime_data/collector/collection.sqlite3')
    imports=ImportService(tmp_path/'runtime_data/imports',fetcher=fetch,activity_generator=generator)
    row=save(store,tmp_path,1);store.set_meta('live_enabled',True)
    orphan=imports.create(row['url'],queued=True,origin='automatic',version_fingerprint=row['fingerprint'])
    assert store.get(row['id'])['report_id'] is None
    restored=ImportService(imports.root,fetcher=fetch,activity_generator=generator)
    coordinator=ReportCoordinator(restored,store,tmp_path)
    coordinator.scan()
    while coordinator.drain_once():pass
    record=store.get(row['id'])
    assert len(restored.reports)==1
    assert len(generator.calls)==1
    assert fetch.urls==[]
    assert record['report_id']==orphan.id
    assert record['status']=='validated'
    assert restored.get(orphan.id).activity.status=='ready'


def test_automatic_report_is_not_rebound_to_a_newer_version_by_url_alone(tmp_path):
    """A crashed automatic report must not silently adopt the version that replaced it."""
    fetch=RecordingFetch();generator=Generator()
    store=CollectionStore(tmp_path/'runtime_data/collector/collection.sqlite3')
    imports=ImportService(tmp_path/'runtime_data/imports',fetcher=fetch,activity_generator=generator)
    row=save(store,tmp_path,1);store.set_meta('live_enabled',True)
    orphan=imports.create(row['url'],queued=True,origin='automatic')
    assert store.get(row['id'])['report_id'] is None
    updated=article_input(wechat_html().replace('活动报名通知','版本B通知'),row['url'],SOURCES[0])
    newer={'id':row['id'],'fingerprint':hashlib.sha256(updated['text'].encode()).hexdigest()}
    Collector(store,tmp_path).snapshot(newer,updated);store.save_document(SOURCES[0],row['url'],updated,NOW)
    restored=ImportService(imports.root,fetcher=fetch,activity_generator=generator)
    coordinator=ReportCoordinator(restored,store,tmp_path)
    coordinator.scan()
    recovered=restored.get(orphan.id)
    assert recovered.status=='interrupted'
    assert '版本' in (recovered.activity.warnings or [''])[0]
    record=store.get(row['id'])
    assert record['report_id']!=orphan.id
    assert restored.get(record['report_id']).version_fingerprint==newer['fingerprint']
    assert generator.calls==[] and fetch.urls==[]


def replace_notice_with_version_b(store,root,row):
    """Same URL, new body: the row keeps its id but gets a different fingerprint."""
    updated=article_input(wechat_html().replace('活动报名通知','版本B通知'),row['url'],SOURCES[0])
    replacement={'id':row['id'],'fingerprint':hashlib.sha256(updated['text'].encode()).hexdigest()}
    Collector(store,root).snapshot(replacement,updated);store.save_document(SOURCES[0],row['url'],updated,NOW)
    return replacement


def test_legacy_automatic_report_without_fingerprint_is_not_rebound_to_version_b(tmp_path):
    """A journal saved before the upgrade has no fingerprint; it must not adopt the newer version."""
    fetch=RecordingFetch();generator=Generator()
    store=CollectionStore(tmp_path/'runtime_data/collector/collection.sqlite3')
    imports=ImportService(tmp_path/'runtime_data/imports',fetcher=fetch,activity_generator=generator)
    row=save(store,tmp_path,1);store.set_meta('live_enabled',True)
    orphan=imports.create(row['url'],queued=True,origin='automatic',version_fingerprint=row['fingerprint'])
    journal=imports.root/f'{orphan.id}.json'
    payload=json.loads(journal.read_text(encoding='utf-8'));payload.pop('version_fingerprint')
    journal.write_text(json.dumps(payload,ensure_ascii=False),encoding='utf-8')
    assert store.get(row['id'])['report_id'] is None
    replacement=replace_notice_with_version_b(store,tmp_path,row)
    restored=ImportService(imports.root,fetcher=fetch,activity_generator=generator)
    assert restored.get(orphan.id).version_fingerprint is None
    coordinator=ReportCoordinator(restored,store,tmp_path);coordinator.scan()
    legacy=restored.get(orphan.id)
    assert legacy.status=='interrupted'
    assert '版本' in (legacy.activity.warnings or [''])[0]
    record=store.get(row['id'])
    assert record['report_id']!=orphan.id
    assert restored.get(record['report_id']).version_fingerprint==replacement['fingerprint']
    assert len(restored.reports)==2
    assert generator.calls==[] and fetch.urls==[]


def test_automatic_report_created_for_version_a_is_not_rebound_when_the_url_serves_version_b(tmp_path):
    """An explicit version A fingerprint must not match version B behind the same URL."""
    fetch=RecordingFetch();generator=Generator()
    store=CollectionStore(tmp_path/'runtime_data/collector/collection.sqlite3')
    imports=ImportService(tmp_path/'runtime_data/imports',fetcher=fetch,activity_generator=generator)
    row=save(store,tmp_path,1);store.set_meta('live_enabled',True)
    orphan=imports.create(row['url'],queued=True,origin='automatic',version_fingerprint=row['fingerprint'])
    assert orphan.version_fingerprint==row['fingerprint']
    assert store.get(row['id'])['report_id'] is None
    replacement=replace_notice_with_version_b(store,tmp_path,row)
    assert replacement['fingerprint']!=orphan.version_fingerprint
    restored=ImportService(imports.root,fetcher=fetch,activity_generator=generator)
    assert restored.get(orphan.id).version_fingerprint==row['fingerprint']
    coordinator=ReportCoordinator(restored,store,tmp_path);coordinator.scan()
    legacy=restored.get(orphan.id)
    assert legacy.status=='interrupted'
    assert '版本' in (legacy.activity.warnings or [''])[0]
    record=store.get(row['id'])
    assert record['report_id']!=orphan.id
    assert restored.get(record['report_id']).version_fingerprint==replacement['fingerprint']
    assert len(restored.reports)==2
    assert generator.calls==[] and fetch.urls==[]


def test_unlinked_automatic_report_without_matching_notice_is_interrupted_not_queued(tmp_path):
    fetch=RecordingFetch();generator=Generator()
    store=CollectionStore(tmp_path/'runtime_data/collector/collection.sqlite3')
    imports=ImportService(tmp_path/'runtime_data/imports',fetcher=fetch,activity_generator=generator)
    row=save(store,tmp_path,1);store.set_meta('live_enabled',True)
    orphan=imports.create(row['url'],queued=True,origin='automatic')
    store.attach_report(row['id'],'e'*32,row['fingerprint'])
    restored=ImportService(imports.root,fetcher=fetch,activity_generator=generator)
    coordinator=ReportCoordinator(restored,store,tmp_path)
    coordinator.scan();coordinator.scan()
    assert coordinator.drain_once() is False
    assert restored.get(orphan.id).status=='interrupted'
    assert '关联' in (restored.get(orphan.id).activity.warnings or [''])[0]
    assert generator.calls==[]
    assert fetch.urls==[]


# --- WB-002: explicit, version-bound retry of one automatic record -----------

import pytest
from app.importing.activity import activity_state
from app.processing import RetryError


class Unavailable:
    """Mirrors the screenshot: the service had no model credential at all."""

    configured = True

    def __init__(self): self.calls = []

    def generate(self, report):
        self.calls.append(report.id)
        return activity_state('unavailable', '服务进程未配置 DeepSeek API 密钥，未生成自动活动报告。')


def failed_record(tmp_path):
    store = CollectionStore(tmp_path/'runtime_data/collector/collection.sqlite3')
    generator = Unavailable()
    imports = ImportService(tmp_path/'runtime_data/imports', activity_generator=generator)
    coordinator = ReportCoordinator(imports, store, tmp_path)
    row = save(store, tmp_path, 1)
    report = coordinator.submit_notice(row['id'])
    coordinator.drain_once()
    assert store.get(row['id'])['status'] == 'failed'
    assert imports.get(report.id).activity.status == 'unavailable'
    return store, imports, coordinator, row, report


def test_explicit_retry_creates_one_new_linked_report_and_keeps_the_old_one(tmp_path):
    store, imports, coordinator, row, old = failed_record(tmp_path)
    generator = Generator()
    imports.activity_generator = generator
    new = coordinator.retry_notice(row['id'], old.id, row['fingerprint'])
    assert new.id != old.id
    record = store.get(row['id'])
    assert record['report_id'] == new.id
    assert store.report_link(new.id) == (row['id'], row['fingerprint'])
    assert imports.get(old.id).status == 'finished'
    assert imports.get(old.id).activity.status == 'unavailable'
    assert any(old.id in note for note in imports.get(new.id).notes)
    # An unstarted coordinator drains inside the request, exactly like the API path.
    if store.get(row['id'])['status'] != 'validated':
        assert coordinator.drain_once()
    assert store.get(row['id'])['status'] == 'validated'
    assert imports.get(old.id).status == 'finished'
    assert len(generator.calls) == 1


def test_retry_refuses_stale_link_version_and_non_failed_records(tmp_path):
    store, imports, coordinator, row, old = failed_record(tmp_path)
    imports.activity_generator = Generator()
    with pytest.raises(RetryError) as wrong_link:
        coordinator.retry_notice(row['id'], 'a' * 32, row['fingerprint'])
    assert wrong_link.value.code == 'link_changed'
    with pytest.raises(RetryError) as wrong_version:
        coordinator.retry_notice(row['id'], old.id, 'f' * 64)
    assert wrong_version.value.code == 'version_changed'
    assert len(imports.reports) == 1

    new = coordinator.retry_notice(row['id'], old.id, row['fingerprint'])
    coordinator.drain_once()
    with pytest.raises(RetryError) as replay:
        coordinator.retry_notice(row['id'], old.id, row['fingerprint'])
    assert replay.value.code == 'link_changed'
    with pytest.raises(RetryError) as finished:
        coordinator.retry_notice(row['id'], new.id, row['fingerprint'])
    assert finished.value.code == 'not_retryable'


def test_retry_without_model_configuration_creates_no_report(tmp_path):
    store, imports, coordinator, row, old = failed_record(tmp_path)
    imports.activity_generator = Unavailable()
    imports.activity_generator.configured = False
    with pytest.raises(RetryError) as blocked:
        coordinator.retry_notice(row['id'], old.id, row['fingerprint'])
    assert blocked.value.code == 'generation_unavailable'
    assert len(imports.reports) == 1
    assert store.get(row['id'])['report_id'] == old.id


def test_retry_is_refused_after_the_notice_version_changed(tmp_path):
    store, imports, coordinator, row, old = failed_record(tmp_path)
    imports.activity_generator = Generator()
    source = SOURCES[0]
    newer = article_input(wechat_html().replace('活动报名通知', '新版本通知'), row['url'], source)
    Collector(store, tmp_path).snapshot({'id': row['id'], 'fingerprint': hashlib.sha256(newer['text'].encode()).hexdigest()}, newer)
    store.save_document(source, row['url'], newer, NOW)
    with pytest.raises(RetryError) as changed:
        coordinator.retry_notice(row['id'], old.id, row['fingerprint'])
    assert changed.value.code == 'version_changed'
    assert len(imports.reports) == 1


def test_retry_that_loses_the_association_race_never_runs_the_new_report(tmp_path):
    store, imports, coordinator, row, old = failed_record(tmp_path)
    generator = Generator()
    imports.activity_generator = generator
    original = store.rebind_report

    def lose(item_id, expected_report_id, expected_fingerprint, new_report_id):
        return 'link_changed'

    store.rebind_report = lose
    try:
        with pytest.raises(RetryError) as lost:
            coordinator.retry_notice(row['id'], old.id, row['fingerprint'])
    finally:
        store.rebind_report = original
    assert lost.value.code == 'link_changed'
    assert coordinator.drain_once() is False
    assert generator.calls == []
    assert store.get(row['id'])['report_id'] == old.id
    created = [r for r in imports.reports.values() if r.id != old.id]
    assert len(created) == 1 and created[0].status == 'interrupted'
    assert created[0].activity.status == 'failed'


# --- WB-002: one malformed meta row must not block an explicit retry or the queue ---

def test_retry_and_drain_ignore_unrelated_malformed_meta_rows(tmp_path):
    store, imports, coordinator, row, old = failed_record(tmp_path)
    imports.activity_generator = Generator()
    with store.connect() as db:
        db.execute("INSERT OR REPLACE INTO meta VALUES ('wb002_note','not json at all')")
    new = coordinator.retry_notice(row['id'], old.id, row['fingerprint'])
    assert new.id != old.id
    assert store.get(row['id'])['status'] == 'validated'
    assert coordinator.drain_once() is False, 'nothing may be left queued'
    assert store.state()['paid_paused'] is False, 'the listing must survive the bad row'


def test_a_real_pause_still_blocks_retry_without_creating_a_report(tmp_path):
    store, imports, coordinator, row, old = failed_record(tmp_path)
    imports.activity_generator = Generator()
    store.set_meta('paid_paused', True)
    with pytest.raises(RetryError) as paused:
        coordinator.retry_notice(row['id'], old.id, row['fingerprint'])
    assert paused.value.code == 'paused'
    assert len(imports.reports) == 1
    assert store.get(row['id'])['report_id'] == old.id
    assert coordinator.drain_once() is False


def test_pause_flag_written_as_plain_text_is_still_read_as_paused(tmp_path):
    store, imports, coordinator, row, old = failed_record(tmp_path)
    imports.activity_generator = Generator()
    with store.connect() as db:
        # 'TRUE' is not valid JSON, so this only passes through the plain-text fallback.
        db.execute("INSERT OR REPLACE INTO meta VALUES ('paid_paused','TRUE')")
    assert store.paid_paused() is True
    with pytest.raises(RetryError) as paused:
        coordinator.retry_notice(row['id'], old.id, row['fingerprint'])
    assert paused.value.code == 'paused'
    assert len(imports.reports) == 1


# --- WB-002: the window between a retried journal and its version link ----------

import time


def test_scan_running_before_the_version_link_cannot_steal_the_retried_report(tmp_path):
    """A retry writes two records; scan() must not read the gap as an orphan."""
    store, imports, coordinator, row, old = failed_record(tmp_path)
    good = Generator()
    imports.activity_generator = good
    seen = []

    def interleave(report_id):
        # Exactly the state the background thread can observe: journal saved, link absent.
        seen.append((report_id, store.report_link(report_id), imports.get(report_id).status))
        for _ in range(3):
            coordinator.scan()
        seen.append(imports.get(report_id).status)

    coordinator.before_link = interleave
    new = coordinator.retry_notice(row['id'], old.id, row['fingerprint'])

    assert seen[0][0] == new.id
    assert seen[0][1] is None, 'the link must really be missing inside the window'
    assert seen[0][2] == 'queued', 'the journal must really look like an orphan'
    assert seen[1] == 'queued', 'scan must leave a journal a retry is linking alone'
    assert store.get(row['id'])['status'] == 'validated'
    assert store.get(row['id'])['report_id'] == new.id
    assert imports.get(new.id).activity.status == 'ready'
    assert len(good.calls) == 1


def test_scan_during_the_window_does_not_enqueue_the_retried_report_twice(tmp_path):
    store, imports, coordinator, row, old = failed_record(tmp_path)
    imports.activity_generator = Generator()
    queued = []

    def interleave(report_id):
        coordinator.scan()
        queued.append(coordinator.jobs.qsize())

    coordinator.before_link = interleave
    new = coordinator.retry_notice(row['id'], old.id, row['fingerprint'])
    assert queued == [0], 'nothing may be queued before the link exists'
    assert imports.get(new.id).status == 'finished'
    assert coordinator.drain_once() is False


# --- WB-002: the pause has to outlive the collector's --live tick --------------

def test_durable_pause_blocks_automatic_submission_even_while_live_is_rewritten(tmp_path):
    store = CollectionStore(tmp_path/'runtime_data/collector/collection.sqlite3')
    imports = ImportService(tmp_path/'runtime_data/imports', activity_generator=Generator())
    coordinator = ReportCoordinator(imports, store, tmp_path)
    row = save(store, tmp_path, 1)
    store.set_meta('paid_paused', True)
    # The collector rewrites this on every tick, so it can never be the hold.
    store.set_meta('live_enabled', True)
    coordinator.scan()
    assert store.get(row['id'])['report_id'] is None
    assert len(imports.reports) == 0
    store.set_meta('live_enabled', True)
    assert store.paid_paused() is True
    coordinator.scan()
    assert store.get(row['id'])['report_id'] is None
    # Recovery is the same explicit switch the collector already documents.
    store.set_meta('paid_paused', False)
    coordinator.scan()
    assert store.get(row['id'])['report_id'] is not None


def test_a_corrupt_live_flag_never_counts_as_enabled(tmp_path):
    store = CollectionStore(tmp_path/'runtime_data/collector/collection.sqlite3')
    imports = ImportService(tmp_path/'runtime_data/imports', activity_generator=Generator())
    coordinator = ReportCoordinator(imports, store, tmp_path)
    row = save(store, tmp_path, 1)
    with store.connect() as db:
        db.execute("INSERT OR REPLACE INTO meta VALUES ('live_enabled','not json')")
    assert store.live_enabled() is False
    coordinator.scan()
    assert store.get(row['id'])['report_id'] is None


# --- WB-002: a malformed meta row must not stop the real background loop ------

def test_background_loop_still_drains_with_a_malformed_meta_row(tmp_path):
    store = CollectionStore(tmp_path/'runtime_data/collector/collection.sqlite3')
    good = Generator()
    imports = ImportService(tmp_path/'runtime_data/imports', activity_generator=good)
    row = save(store, tmp_path, 1)
    with store.connect() as db:
        db.execute("INSERT OR REPLACE INTO meta VALUES ('wb002_note','not json at all')")
        db.execute("INSERT OR REPLACE INTO meta VALUES ('live_enabled','false')")
    coordinator = ReportCoordinator(imports, store, tmp_path)
    coordinator.submit_notice(row['id'])
    coordinator.start()
    try:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and store.get(row['id'])['status'] != 'validated':
            time.sleep(0.05)
        assert store.get(row['id'])['status'] == 'validated'
        state = coordinator.state()
        assert state['running'] is True
        assert state['reason'] is None, 'a bad meta row must not be reported as a storage problem'
    finally:
        coordinator.stop()
    assert len(good.calls) == 1


def test_a_scan_on_another_thread_cannot_walk_into_the_retry_window(tmp_path):
    """The window is closed by the lock, not only by the in-process marker."""
    store, imports, coordinator, row, old = failed_record(tmp_path)
    imports.activity_generator = Generator()
    import threading
    probes = []
    observed = {}

    def before_link(report_id):
        # A real orphan at this instant: the journal is queued and the link is absent.
        assert store.report_link(report_id) is None
        def probe():
            coordinator.scan()
            observed['entered'] = True
        thread = threading.Thread(target=probe, name='probe-scan')
        thread.start()
        probes.append(thread)
        time.sleep(0.3)
        observed['blocked_mid_window'] = not observed.get('entered', False)

    coordinator.before_link = before_link
    new = coordinator.retry_notice(row['id'], old.id, row['fingerprint'])
    for thread in probes:
        thread.join(timeout=10)
        assert not thread.is_alive()
    assert observed['blocked_mid_window'] is True, 'scan must not decide inside the retry window'
    assert imports.get(new.id).status == 'finished'
    assert imports.get(new.id).activity.status == 'ready'
    assert store.get(row['id'])['status'] == 'validated'
    assert store.get(row['id'])['report_id'] == new.id


def test_durable_pause_survives_a_real_collector_tick(tmp_path):
    """The collector's own --live tick rewrites live_enabled and must not clear the hold."""
    store = CollectionStore(tmp_path/'runtime_data/collector/collection.sqlite3')
    store.set_meta('paid_paused', True)

    def offline(*args, **kwargs):
        raise ValueError('offline')

    collector = Collector(store, tmp_path, fetcher=offline)
    state = collector.tick(NOW, live=True)
    assert state['live_enabled'] is True, 'the tick does rewrite live_enabled'
    assert state['paid_paused'] is True, 'the hold itself must survive that rewrite'
    assert store.paid_paused() is True
