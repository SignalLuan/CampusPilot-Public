"""Read-only deployment prerequisites; no credentials or private data in output.

Passing this checker is a prerequisite, not a claim that cloud, HTTPS or browser
collection has been tested. Run using the service environment on the target host.
"""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import platform
import shutil
import sqlite3
import subprocess
import sys
from urllib.parse import urlsplit


def _absolute_path(value):
    if not value:
        return None
    path = Path(value)
    if not path.is_absolute() or any(p.is_symlink() or p.is_junction() for p in (path, *path.parents)):
        return None
    if path.exists() and not path.is_file():
        return None
    if any(p.exists() and not p.is_dir() for p in path.parents):
        return None
    return path.resolve()


def _version(binary):
    if not binary:
        return ()
    try:
        result = subprocess.run([binary, '--version'], capture_output=True, timeout=10,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return tuple(int(v) for v in result.stdout.decode('ascii').strip().lstrip('v').split('.')[:3])
    except (OSError, ValueError, UnicodeError, subprocess.TimeoutExpired):
        return ()


def inspect_environment(project, *, env=None, system=None, allow_loopback=False):
    env = os.environ if env is None else env
    project = Path(project)
    checks = []

    def add(code, ok):
        checks.append({'code':code, 'ok':bool(ok)})

    add('python_313_required', sys.version_info[:2] == (3, 13))
    powershell = Path(env.get('SystemRoot',r'C:\Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'
    add('windows_ocr_required', (system or platform.system()) == 'Windows' and powershell.is_file()
        and (project/'backend/app/importing/image_text_runner.ps1').is_file())
    add('backend_dependencies', all(importlib.util.find_spec(name) for name in ('fastapi', 'uvicorn', 'pypdf', 'tzdata', 'jsonschema')))
    add('node_2420_required', _version(shutil.which('node')) >= (24, 20, 0))
    # npm CLI is JavaScript; invoke through Node rather than a Windows batch shell.
    node = shutil.which('node')
    npm_cli = Path(node).parent/'node_modules/npm/bin/npm-cli.js' if node else None
    try:
        npm_result = subprocess.run([node, str(npm_cli), '--version'],capture_output=True,timeout=10,
                                   creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) if npm_cli and npm_cli.is_file() else None
        npm_version = tuple(map(int,npm_result.stdout.decode('ascii').strip().split('.'))) if npm_result else ()
    except (OSError,ValueError,UnicodeError,subprocess.TimeoutExpired):
        npm_version = ()
    add('npm_1119_required', npm_version >= (11,19,0))
    try:
        origin = urlsplit(env.get('CAMPUSPILOT_SITE_ORIGIN', ''))
        local = allow_loopback and origin.scheme == 'http' and origin.hostname in ('127.0.0.1','localhost','::1')
        add('https_origin_required', (origin.scheme=='https' or local) and origin.hostname
            and not (origin.username or origin.password or origin.path or origin.query or origin.fragment) and origin.port != 0)
    except ValueError:
        add('https_origin_required',False)
    accounts = _absolute_path(env.get('CAMPUSPILOT_ACCOUNTS_DB'))
    budget = _absolute_path(env.get('CAMPUSPILOT_MODEL_BUDGET_DB'))
    add('accounts_database_required', accounts is not None)
    add('shared_budget_required', budget is not None and budget != accounts)
    try:
        configured_limit = env.get('CAMPUSPILOT_MODEL_DAILY_LIMIT','unlimited').strip().lower()
        limit = -1 if configured_limit=='unlimited' else int(configured_limit)
        valid_limit = configured_limit=='unlimited' or 0 <= limit <= 1000
    except ValueError:
        valid_limit = False
    add('daily_limit_valid',valid_limit)
    # A missing file is uninitialized, not an agreement. Treat typos as blockers
    # so switching owners cannot silently reset previously consumed requests.
    policy_ok = budget is not None and valid_limit and budget.is_file()
    if policy_ok:
        try:
            db = sqlite3.connect(budget.as_uri()+'?mode=ro',uri=True)
            try:
                policy = db.execute("SELECT value FROM model_budget_policy WHERE name='daily_limit'").fetchone()
                policy_ok = policy is not None and policy[0] == limit
            finally:
                db.close()
        except sqlite3.Error:
            policy_ok = False
    add('budget_policy_agreement',policy_ok)
    add('model_configured',bool(env.get('DEEPSEEK_API_KEY','').strip()))
    for key, relative, code in (
        ('CAMPUSPILOT_BROWSER_READER_BINARY','.tools/browser/node_modules/@agent-browser/cli-win32-x64-msvc/bin/agent-browser.exe','public_reader_binary'),
        ('CAMPUSPILOT_BROWSER_EXECUTABLE','.tools/browser/chrome/chrome.exe','public_reader_chromium'),
    ):
        if env.get(key):
            path = Path(env[key])
            found = path.is_absolute() and path.is_file()
        else:
            found = any((p/relative).is_file() for p in (project,*project.parents))
        add(code,found)
    add('frontend_dependencies',(project/'frontend/node_modules/next/dist/bin/next').is_file())
    add('frontend_production_build',(project/'frontend/.next/BUILD_ID').is_file())
    return {'scope':'local' if allow_loopback else 'deployment',
            'ready':all(c['ok'] for c in checks),'checks':checks,
            'remaining':['target_host_browser_and_ocr','https_end_to_end','restart_and_backup_restore','load_and_cost_measurement']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project',type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument('--allow-loopback',action='store_true')
    args=parser.parse_args()
    result=inspect_environment(args.project,allow_loopback=args.allow_loopback)
    print(json.dumps(result,ensure_ascii=False))
    return 0 if result['ready'] else 1


if __name__=='__main__':
    raise SystemExit(main())
