import sqlite3
import pytest
from app.model_budget import ModelBudget,BudgetRefused

def test_unlimited_mode_has_no_daily_ceiling_and_keeps_idempotency(tmp_path):
    budget=ModelBudget(tmp_path/'budget.sqlite3',limit=None)
    for index in range(25):
        with budget.request(f'{index:032x}'):pass
    assert budget.available()
    assert budget.stats()['used']==25 and budget.stats()['limit'] is None and budget.stats()['remaining'] is None
    with pytest.raises(BudgetRefused,match='duplicate'):
        with budget.request('0'*32):pass

def test_explicit_policy_migration_preserves_every_existing_request(tmp_path):
    path=tmp_path/'budget.sqlite3';old=ModelBudget(path,limit=6)
    for index in range(6):
        with old.request(f'{index:032x}'):pass
    assert not old.available()
    with pytest.raises(ValueError,match='model_budget_policy_mismatch'):ModelBudget(path,limit=None)
    with sqlite3.connect(path) as db:
        before=db.execute('SELECT * FROM model_calls ORDER BY report_id').fetchall()
        db.execute("UPDATE model_budget_policy SET value=-1 WHERE name='daily_limit' AND value=6")
    new=ModelBudget(path,limit=None)
    with new.request(f'{6:032x}'):pass
    with sqlite3.connect(path) as db:assert db.execute('SELECT * FROM model_calls WHERE report_id!=? ORDER BY report_id',(f'{6:032x}',)).fetchall()==before
    assert new.available() and new.stats()['used']==7
    with pytest.raises(ValueError,match='model_budget_policy_mismatch'):ModelBudget(path,limit=6)

def test_environment_parser_accepts_unlimited_but_rejects_invalid_limits():
    from app.model_budget import parse_daily_limit
    assert parse_daily_limit('unlimited') is None
    assert parse_daily_limit('6')==6 and parse_daily_limit('0')==0
    for bad in ('-1','1001','nope',True):
        with pytest.raises(ValueError):parse_daily_limit(bad)

def test_preflight_accepts_existing_unlimited_policy_without_mutation(tmp_path):
    from test_trial_environment import checker
    path=tmp_path/'budget.sqlite3';ModelBudget(path,limit=None)
    before=path.read_bytes()
    result=checker().inspect_environment(tmp_path,env={'CAMPUSPILOT_MODEL_BUDGET_DB':str(path),'CAMPUSPILOT_MODEL_DAILY_LIMIT':'unlimited'},system='Windows')
    flags={item['code']:item['ok'] for item in result['checks']}
    assert flags['daily_limit_valid'] and flags['budget_policy_agreement']
    assert path.read_bytes()==before

def test_report_and_chat_share_unlimited_accounting_without_budget_pause(public_data,tmp_path):
    from app.main import create_app
    from conftest import SCHEMA_PATH
    app=create_app(catalog_path=public_data.catalog_path,data_root=public_data.data_root,schema_path=SCHEMA_PATH,
       accounts_db_path=tmp_path/'accounts.sqlite3',auth_origin='http://127.0.0.1:3000',report_daily_limit=None)
    for index in range(8):
        with app.state.model_budget.request(f'{index:032x}'):pass
    assert not app.state.report_coordinator.budget_wait()
    assert not app.state.report_coordinator.state()['paused']
