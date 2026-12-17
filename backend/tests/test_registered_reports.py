from dataclasses import replace
from datetime import datetime,timezone
import hashlib

from app.collection.config import SOURCES
from app.collection.html import article_input
from app.collection.store import CollectionStore
from app.collection.worker import Collector
from app.importing.service import ImportService
from app.processing import ReportCoordinator
from test_unified_reports import Generator,save
from test_wechat_collection import wechat_html


def test_registered_source_uses_saved_snapshot_and_one_shared_report_without_live_flag(tmp_path):
    source=replace(SOURCES[0],id='wx-new-registered')
    url='https://mp.weixin.qq.com/s/RegisteredReportExample'
    prepared=article_input(wechat_html(),url,source)
    snapshot_root=tmp_path/'separate-source-snapshots';store=CollectionStore(tmp_path/'collection.sqlite3')
    job={'id':hashlib.sha256(url.encode()).hexdigest()[:32],'fingerprint':hashlib.sha256(prepared['text'].encode()).hexdigest()}
    Collector(store,snapshot_root).snapshot(job,prepared)
    row=store.save_document(source,url,prepared,datetime.now(timezone.utc))
    generator=Generator()
    class NoNetwork:
        def fetch(self,*args):raise AssertionError('must reuse saved snapshot')
    imports=ImportService(tmp_path/'imports',fetcher=NoNetwork(),activity_generator=generator)
    coordinator=ReportCoordinator(imports,store,tmp_path,sources_provider=lambda:(source,),snapshot_root_provider=lambda row:snapshot_root,automatic_source_ids_provider=lambda:(source.id,))
    assert not store.live_enabled()
    coordinator.scan();coordinator.scan();assert coordinator.drain_once()
    record=store.get(row['id']);report=imports.get(record['report_id'])
    assert record['status']=='validated' and report.activity.status=='ready'
    assert report.body.status=='read' and len(generator.calls)==1
    coordinator.scan();assert not coordinator.drain_once();assert len(generator.calls)==1
    restored=ImportService(imports.root,fetcher=NoNetwork(),activity_generator=generator)
    after=ReportCoordinator(restored,store,tmp_path,sources_provider=lambda:(source,),snapshot_root_provider=lambda row:snapshot_root,automatic_source_ids_provider=lambda:(source.id,))
    after.scan();assert not after.drain_once() and len(generator.calls)==1


def test_budget_exhaustion_keeps_reports_queued_and_resumes_next_beijing_day(tmp_path):
    from app.model_budget import ModelBudget
    now=[datetime(2026,11,28,15,59,tzinfo=timezone.utc)]
    budget=ModelBudget(tmp_path/'budget.sqlite3',limit=1,clock=lambda:now[0])
    with budget.request('f'*32):pass
    store=CollectionStore(tmp_path/'collection.sqlite3');generator=Generator()
    imports=ImportService(tmp_path/'imports',activity_generator=generator)
    row=save(store,tmp_path,1)
    coordinator=ReportCoordinator(imports,store,tmp_path,model_budget=budget)
    report=coordinator.submit_notice(row['id'])
    assert not coordinator.drain_once()
    assert imports.get(report.id).status=='queued' and not generator.calls
    assert coordinator.state()['paused'] and '限额' in coordinator.state()['reason']
    now[0]=datetime(2026,11,28,16,1,tzinfo=timezone.utc)
    assert coordinator.drain_once() and imports.get(report.id).activity.status=='ready'


def test_account_application_automatically_reports_new_sources_and_projects_local_queue(public_data,tmp_path):
    from test_accounts import setup,register
    from test_source_approval import candidate,HTML
    app,api=setup(public_data,tmp_path)
    user,cookie=register(app,api,'reviewer');owner=user.json()['user']['id']
    with app.state.account_service.connect() as db:db.execute("UPDATE users SET role='admin' WHERE id=?",(owner,))
    item=candidate(app,owner)
    connected=app.state.subscription_service.connect(owner,item['id'])['requests'][0]
    day=app.state.subscription_service._day_start()[:10]
    app.state.registered_collector.discovery=lambda source:{'urls':[connected['url']],'state':'checked'}
    app.state.registered_collector.fetcher=lambda *args:HTML.replace('2026-11-28',day)
    app.state.registered_collector.run_once()
    generator=Generator();app.state.import_service.activity_generator=generator
    coordinator=app.state.report_coordinator
    coordinator.scan()
    assert coordinator.jobs.qsize()==1
    assert coordinator.drain_once()
    detail=api.get('/api/v1/updates/'+api.get('/api/v1/updates').json()['items'][0]['id']).json()
    assert detail['report']['activity']['status']=='ready' and detail['status']=='validated'
    assert len(generator.calls)==1


def test_shared_feed_includes_local_report_queue_status(public_data,tmp_path):
    from app.main import create_app
    from conftest import ASGIClient,SCHEMA_PATH
    public_data.add()
    class Feed:
        def listing(self):return {'items':[],'total':0,'state':{'processing':{'running':True,'queued':2,'analyzing':False,'paused':False,'reason':None}}}
    app=create_app(catalog_path=public_data.catalog_path,data_root=public_data.data_root,schema_path=SCHEMA_PATH,
        accounts_db_path=tmp_path/'accounts.sqlite3',auth_origin='http://127.0.0.1:3104',public_feed=Feed())
    app.state.report_coordinator.state=lambda:{'running':True,'queued':1,'analyzing':True,'paused':False,'reason':None}
    state=ASGIClient(app).get('/api/v1/updates').json()['state']['processing']
    assert state['queued']==3 and state['analyzing'] is True
