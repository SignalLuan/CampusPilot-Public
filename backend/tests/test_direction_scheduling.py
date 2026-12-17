import json

from app.collection.store import CollectionStore
from app.importing.activity import ActivityGenerator
from app.importing.service import ImportService
from app.processing import ReportCoordinator
from test_direction_scoring import engine,document,item,PROFILE
from test_unified_reports import save,Generator


def test_direction_request_keeps_report_queued_until_shared_slot_released(tmp_path):
    scorer,budget,_=engine(tmp_path)
    store=CollectionStore(tmp_path/'collection.sqlite3')
    imports=ImportService(tmp_path/'imports',activity_generator=ActivityGenerator(api_key='synthetic',call_budget=budget))
    coordinator=ReportCoordinator(imports,store,tmp_path,model_budget=budget)
    row=save(store,tmp_path,1);report=coordinator.submit_notice(row['id'])
    observed=[]
    def scoring_transport(request):
        observed.append(coordinator.drain_once())
        assert imports.get(report.id).status=='queued'
        assert store.get(row['id'])['status']=='queued'
        return json.dumps({'items':[item()]}).encode()
    scorer.generator._transport=scoring_transport
    rating=scorer.evaluate_batch(PROFILE,[document()],'e'*32)['article:1']
    assert rating['status']=='complete' and observed==[False]
    assert coordinator.jobs.qsize()==1
    imports.activity_generator=Generator()
    assert coordinator.drain_once()
    assert imports.get(report.id).activity.status=='ready'
