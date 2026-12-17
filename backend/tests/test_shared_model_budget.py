"""Two API owners must share payment decisions without sharing private stores."""
import json
from types import SimpleNamespace

import pytest

from app.importing.activity import ActivityGenerator
from app.model_budget import ModelBudget
from test_activity import report


def test_process_crash_keeps_reservation_and_deduplicates_after_restart(tmp_path):
    import os
    import sqlite3
    import subprocess
    import sys
    path = tmp_path/'budget.sqlite3'
    script = ('import os,sys; from app.model_budget import ModelBudget\n'
              'budget=ModelBudget(sys.argv[1],limit=1)\n'
              "with budget.request('a'*32): os._exit(0)\n")
    env = {k:v for k,v in os.environ.items() if not any(x in k.upper() for x in ('API_KEY','SECRET','TOKEN','PROXY'))}
    completed = subprocess.run([sys.executable,'-c',script,str(path)],env=env,timeout=15,capture_output=True)
    assert completed.returncode == 0
    restarted=ModelBudget(path,limit=1)
    assert restarted.stats()['used'] == 1 and not restarted.available()
    with sqlite3.connect(path) as db:
        assert db.execute('SELECT status FROM model_calls').fetchone()[0]=='reserved'
    from app.model_budget import BudgetRefused
    with pytest.raises(BudgetRefused) as caught:
        with restarted.request('a'*32):
            pytest.fail('uncertain request must never be sent again')
    assert caught.value.code=='duplicate'


def test_all_app_modes_can_explicitly_share_one_ledger(public_data, tmp_path):
    from app.main import create_app
    from conftest import SCHEMA_PATH
    shared = tmp_path / 'shared-budget.sqlite3'
    common = dict(data_root=public_data.data_root, catalog_path=public_data.catalog_path,
                  schema_path=SCHEMA_PATH, model_budget_path=shared, report_daily_limit=1)
    plain = create_app(**common, import_root=tmp_path/'plain/imports')
    account = create_app(**common, accounts_db_path=tmp_path/'accounts.sqlite3',
                         auth_origin='http://127.0.0.1:3104', import_root=tmp_path/'account/imports')
    assert plain.state.model_budget.path == account.state.model_budget.path == shared
    assert plain.state.import_service.activity_generator.call_budget is plain.state.model_budget
    with plain.state.model_budget.request('a'*32):
        pass
    assert account.state.model_budget.stats()['remaining'] == 0
    assert account.state.report_coordinator.budget_wait()


def test_different_limits_cannot_bypass_a_shared_ledger(tmp_path):
    path = tmp_path/'budget.sqlite3'
    first = ModelBudget(path, limit=1)
    with first.request('a'*32):
        pass
    with pytest.raises(ValueError, match='model_budget_policy_mismatch'):
        other = ModelBudget(path, limit=100)
        other.stats()


def test_launcher_does_not_trust_legacy_budget_module(public_data, tmp_path, monkeypatch):
    import importlib.util
    from pathlib import Path
    import sys
    root=Path(__file__).resolve().parents[2]
    spec=importlib.util.spec_from_file_location('trial_legacy_launcher',root/'scripts/serve_with_retention.py')
    launcher=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(launcher)
    shared=tmp_path/'budget.sqlite3'
    ModelBudget(shared,limit=1)
    class OldBudget:
        def __init__(self,*args,**kwargs):pass
    monkeypatch.setitem(sys.modules,'app.model_budget',SimpleNamespace(ModelBudget=OldBudget,BudgetRefused=Exception))
    with pytest.raises(ValueError,match='model_budget_policy_mismatch'):
        launcher.build_app(root/'backend',tmp_path/'accounts.sqlite3',
            data_root=public_data.data_root,import_root=tmp_path/'legacy/imports',
            collection_db=tmp_path/'legacy/collection.sqlite3',model_budget_db=shared,model_daily_limit=100)


def legacy_app(tmp_path, transport):
    from app.importing.service import ImportService
    from app.processing import ReportCoordinator
    from app.collection.store import CollectionStore
    # No call_budget: this is the interface exposed by the legacy generator.
    generator = ActivityGenerator(api_key='synthetic', transport=transport)
    imports = ImportService(tmp_path/'legacy/imports', activity_generator=generator)
    coordinator = ReportCoordinator(imports, CollectionStore(tmp_path/'legacy/collection.sqlite3'), tmp_path)
    app = SimpleNamespace(state=SimpleNamespace(import_service=imports, report_coordinator=coordinator))
    return app, generator


def test_legacy_transport_and_modern_report_consume_the_same_cap(tmp_path):
    from app.legacy_budget import attach_legacy_budget
    budget = ModelBudget(tmp_path/'budget.sqlite3', limit=2)
    sent = []
    transport = lambda request: sent.append(json.loads(request.data)['model']) or b'{}'
    app, original = legacy_app(tmp_path, transport)
    attach_legacy_budget(app, budget)
    guarded = app.state.import_service.activity_generator
    unread = report().model_copy(deep=True)
    unread.body.status = 'unread'
    assert guarded.generate(unread).status == 'unavailable'
    assert budget.stats()['used'] == 0
    guarded.generate(report())
    modern = ActivityGenerator(api_key='synthetic', transport=transport, call_budget=budget)
    modern.generate(report().model_copy(update={'id':'b'*32}))
    result = guarded.generate(report().model_copy(update={'id':'c'*32}))
    assert len(sent) == 2 and budget.stats()['remaining'] == 0
    assert any('限额' in warning for warning in result.warnings)
    assert original._transport is transport, 'the original generator must be restored after each job'


def test_legacy_success_is_preserved_and_duplicate_is_not_sent(tmp_path):
    from app.legacy_budget import attach_legacy_budget
    budget = ModelBudget(tmp_path/'budget.sqlite3')
    payload = json.dumps({'title_unit_id':'u0001','sections':[{'id':'overview','unit_ids':['u0001']}]}).encode()
    app, original = legacy_app(tmp_path, lambda _: payload)
    expected = original.generate(report())
    attach_legacy_budget(app, budget)
    guarded = app.state.import_service.activity_generator
    assert guarded.generate(report()) == expected
    result = guarded.generate(report())
    assert any('重复' in warning for warning in result.warnings)
    assert budget.stats()['used'] == 1


def test_legacy_queue_stays_queued_during_shared_work_and_at_limit(tmp_path):
    from app.legacy_budget import attach_legacy_budget
    from app.collection.store import CollectionStore
    from app.importing.service import ImportService
    from app.processing import ReportCoordinator
    budget = ModelBudget(tmp_path/'budget.sqlite3', limit=1)
    imports = ImportService(tmp_path/'imports', activity_generator=ActivityGenerator(api_key='synthetic'))
    coordinator = ReportCoordinator(imports, CollectionStore(tmp_path/'collection.sqlite3'), tmp_path)
    queued = imports.create('https://example.sysu.edu.cn/article/1', queued=True)
    coordinator.enqueue(queued.id)
    app = SimpleNamespace(state=SimpleNamespace(import_service=imports, report_coordinator=coordinator))
    attach_legacy_budget(app, budget)
    with budget.work_slot():
        assert coordinator.drain_once() is False
    with budget.request('a'*32):
        pass
    assert coordinator.drain_once() is False
    assert coordinator.jobs.qsize() == 1 and imports.get(queued.id).status == 'queued'
    assert coordinator.state()['paused'] is True
