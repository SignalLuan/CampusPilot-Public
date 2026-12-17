"""Deployment checks are read-only and never echo values supplied in secrets."""
import importlib.util
import json
from pathlib import Path


def checker():
    path = Path(__file__).resolve().parents[2]/'scripts/check_trial_environment.py'
    spec = importlib.util.spec_from_file_location('trial_check', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_preflight_rejects_public_http_and_missing_shared_budget_without_echoing_values(tmp_path):
    check = checker()
    secret = 'synthetic-private-value-never-print'
    env = {'CAMPUSPILOT_SITE_ORIGIN':'http://example.com', 'DEEPSEEK_API_KEY':secret,
           'CAMPUSPILOT_ACCOUNTS_DB':str(tmp_path/'accounts.sqlite3')}
    result = check.inspect_environment(tmp_path, env=env, system='Windows')
    codes = {item['code'] for item in result['checks'] if not item['ok']}
    assert {'https_origin_required','shared_budget_required'} <= codes
    assert result['ready'] is False and secret not in json.dumps(result)
    assert list(tmp_path.iterdir()) == [], 'checking must not create a database or runtime'


def test_preflight_identifies_unsupported_ocr_and_requires_explicit_loopback_opt_in(tmp_path):
    check = checker()
    env = {'CAMPUSPILOT_SITE_ORIGIN':'http://127.0.0.1:3909',
           'CAMPUSPILOT_MODEL_BUDGET_DB':str(tmp_path/'budget.sqlite3'),
           'CAMPUSPILOT_ACCOUNTS_DB':str(tmp_path/'accounts.sqlite3')}
    public = check.inspect_environment(tmp_path, env=env, system='Linux')
    assert any(c['code']=='windows_ocr_required' and not c['ok'] for c in public['checks'])
    assert any(c['code']=='https_origin_required' and not c['ok'] for c in public['checks'])
    local = check.inspect_environment(tmp_path, env=env, system='Windows', allow_loopback=True)
    assert any(c['code']=='https_origin_required' and c['ok'] for c in local['checks'])
    assert local['scope']=='local' and not local['ready']


def test_preflight_checks_existing_budget_policy_readonly(tmp_path):
    from app.model_budget import ModelBudget
    check = checker()
    budget_path=tmp_path/'budget.sqlite3'
    budget=ModelBudget(budget_path,limit=1)
    with budget.request('a'*32):pass
    before=budget_path.read_bytes()
    env={'CAMPUSPILOT_MODEL_BUDGET_DB':str(budget_path),'CAMPUSPILOT_MODEL_DAILY_LIMIT':'2'}
    result=check.inspect_environment(tmp_path,env=env,system='Windows')
    assert any(c['code']=='budget_policy_agreement' and not c['ok'] for c in result['checks'])
    assert budget_path.read_bytes()==before


def test_preflight_rejects_unusable_paths_relative_binary_and_missing_history(tmp_path, monkeypatch):
    check=checker()
    monkeypatch.chdir(tmp_path)
    (tmp_path/'reader.exe').write_bytes(b'fixture')
    (tmp_path/'not-a-directory').write_text('fixture')
    env={'CAMPUSPILOT_ACCOUNTS_DB':str(tmp_path),
         'CAMPUSPILOT_MODEL_BUDGET_DB':str(tmp_path/'not-a-directory/budget.sqlite3'),
         'CAMPUSPILOT_BROWSER_READER_BINARY':'reader.exe'}
    result=check.inspect_environment(tmp_path,env=env,system='Windows')
    failed={c['code'] for c in result['checks'] if not c['ok']}
    assert {'accounts_database_required','shared_budget_required','public_reader_binary','windows_ocr_required'} <= failed
    fresh=check.inspect_environment(tmp_path,env={'CAMPUSPILOT_MODEL_BUDGET_DB':str(tmp_path/'typo.sqlite3')},system='Windows')
    assert any(c['code']=='budget_policy_agreement' and not c['ok'] for c in fresh['checks'])
