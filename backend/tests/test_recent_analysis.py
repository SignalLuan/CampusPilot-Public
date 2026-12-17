import json
from datetime import datetime,timezone
from app.collection.config import SOURCES
from app.collection.store import CollectionStore
from app.processing import ReportCoordinator
from app.importing.service import ImportService
from test_unified_reports import save,Generator

def test_all_pending_candidates_returned_without_one_hundred_article_cap(tmp_path):
    store=CollectionStore(tmp_path/'collection.sqlite3')
    for i in range(101):save(store,tmp_path,i)
    assert len(store.pending_reports((SOURCES[0].id,)))==101

def test_automatic_analysis_skips_earlier_history_but_queues_new_publication(tmp_path):
    store=CollectionStore(tmp_path/'collection.sqlite3');store.set_meta('live_enabled',True)
    old=save(store,tmp_path,1);new=save(store,tmp_path,2)
    with store.connect() as db:
        metadata=json.loads(new['metadata']);metadata['published_date']='2026-12-02'
        db.execute('UPDATE notices SET metadata=? WHERE id=?',(json.dumps(metadata),new['id']))
    imports=ImportService(tmp_path/'imports',activity_generator=Generator())
    coordinator=ReportCoordinator(imports,store,tmp_path)
    coordinator.automatic_notice_filter=lambda row:json.loads(row['metadata'])['published_date']>='2026-12-02'
    coordinator.scan()
    assert store.get(old['id'])['report_id'] is None
    assert store.get(old['id'])['status']=='interrupted'
    assert store.get(new['id'])['report_id'] is not None


def test_window_held_placeholder_reactivates_when_follow_becomes_eligible(tmp_path):
    store=CollectionStore(tmp_path/'collection.sqlite3');store.set_meta('live_enabled',True)
    row=save(store,tmp_path,1)
    imports=ImportService(tmp_path/'imports',activity_generator=Generator())
    coordinator=ReportCoordinator(imports,store,tmp_path)
    coordinator.automatic_notice_filter=lambda row:False
    coordinator.scan()
    assert store.get(row['id'])['report_id'] is None
    coordinator.automatic_notice_filter=lambda row:True
    coordinator.scan()
    assert store.get(row['id'])['report_id'] is not None


def test_real_interrupted_reportless_failure_is_not_automatically_retried(tmp_path):
    store=CollectionStore(tmp_path/'collection.sqlite3');store.set_meta('live_enabled',True)
    row=save(store,tmp_path,1);store.report_state(row['id'],'interrupted','real_failure')
    coordinator=ReportCoordinator(ImportService(tmp_path/'imports',activity_generator=Generator()),store,tmp_path)
    coordinator.automatic_notice_filter=lambda row:True
    coordinator.scan()
    assert store.get(row['id'])['report_id'] is None


def test_snapshot_routing_remains_stable_when_retention_stages_a_directory(public_data,tmp_path):
    from test_accounts import setup
    app,api=setup(public_data,tmp_path)
    row={'id':'a'*32,'fingerprint':'b'*64,'source_id':'wx-custom'}
    coordinator=app.state.report_coordinator
    root=coordinator.snapshot_root_provider(row)
    directory=root/'data/samples'/('AUTO_'+row['id']+'_'+row['fingerprint'][:16])
    directory.mkdir(parents=True)
    directory.rename(directory.with_name('.retention-test-'+directory.name))
    assert coordinator.snapshot_root_provider(row)==root
    row['source_id']=SOURCES[0].id
    assert coordinator.snapshot_root_provider(row)==public_data.data_root.parent


def test_cli_worker_does_not_own_api_monitored_wechat_sources(tmp_path,monkeypatch):
    from app.collection import worker
    captured=[]
    class Probe:
        def __init__(self,store,**kwargs):captured.extend(kwargs['sources']);self.store=store
        def tick(self,*args,**kwargs):return self.store.state()
    monkeypatch.setattr(worker,'ROOT',tmp_path)
    monkeypatch.setattr(worker,'DEFAULT_DB',tmp_path/'collection.sqlite3')
    monkeypatch.setattr(worker,'Collector',Probe)
    monkeypatch.setattr(worker.sys,'argv',['worker'])
    worker.main()
    assert captured and all(not s.wechat_only for s in captured)
