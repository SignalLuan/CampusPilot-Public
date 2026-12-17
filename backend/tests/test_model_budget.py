from datetime import datetime,timezone
import threading
import pytest


def test_daily_budget_is_shared_atomic_and_failed_attempts_are_not_refunded(tmp_path):
    from app.model_budget import ModelBudget,BudgetRefused
    now=[datetime(2026,11,28,15,59,tzinfo=timezone.utc)]
    a=ModelBudget(tmp_path/'budget.sqlite3',limit=2,clock=lambda:now[0])
    b=ModelBudget(a.path,limit=2,clock=lambda:now[0])
    with a.request('a'*32):pass
    with pytest.raises(OSError):
        with b.request('b'*32):raise OSError('synthetic failure')
    assert a.stats()['used']==2 and not b.available()
    with pytest.raises(BudgetRefused):
        with a.request('c'*32):pytest.fail('limit must refuse before request')
    now[0]=datetime(2026,11,28,16,1,tzinfo=timezone.utc)
    assert a.available() and a.stats()['day']=='2026-11-29'
    with a.request('c'*32):pass
    with pytest.raises(BudgetRefused):
        with b.request('a'*32):pytest.fail('same report may not be paid twice')


def test_concurrent_model_clients_share_one_request_slot(tmp_path):
    from app.model_budget import ModelBudget,BudgetRefused
    a=ModelBudget(tmp_path/'budget.sqlite3',limit=10);b=ModelBudget(a.path,limit=10)
    started=threading.Event();release=threading.Event()
    def request():
        with a.request('a'*32):started.set();assert release.wait(3)
    worker=threading.Thread(target=request);worker.start()
    try:
        assert started.wait(2)
        with pytest.raises(BudgetRefused):
            with b.request('b'*32):pytest.fail('parallel request must be refused')
    finally:release.set();worker.join(3)
    assert a.stats()['used']==1


def test_activity_budget_counts_actual_transport_and_covers_all_report_origins(tmp_path):
    from app.model_budget import ModelBudget
    from app.importing.activity import ActivityGenerator
    from test_activity import report
    budget=ModelBudget(tmp_path/'budget.sqlite3',limit=1);calls=[]
    generator=ActivityGenerator(api_key='synthetic-credential',transport=lambda request:calls.append(1) or b'{}',call_budget=budget)
    missing=report();missing.body.status='unread'
    generator.generate(missing);assert budget.stats()['used']==0
    generator.generate(report());assert len(calls)==1 and budget.stats()['used']==1
    other=report().model_copy(update={'id':'b'*32,'origin':'manual'})
    result=generator.generate(other)
    assert len(calls)==1 and result.status=='failed'
    assert any('限额' in warning for warning in result.warnings)
