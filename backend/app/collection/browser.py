"""Read public WeChat pages in a project-owned Chrome, without importing user sessions."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import signal
import uuid

ROOT=Path(__file__).resolve().parents[3]


def chrome_executable():
    for name in ('chrome','chromium','google-chrome','chromium-browser'):
        found=shutil.which(name)
        if found:return found
    for env,path in [('PROGRAMFILES','Google/Chrome/Application/chrome.exe'),('PROGRAMFILES(X86)','Google/Chrome/Application/chrome.exe'),('LOCALAPPDATA','Google/Chrome/Application/chrome.exe')]:
        if os.environ.get(env):
            candidate=Path(os.environ[env])/path
            if candidate.is_file():return str(candidate)
    cache=Path.home()/'.agent-browser/browsers'
    for candidate in sorted(cache.glob('chrome-*/chrome.exe'),reverse=True):
        if candidate.is_file():return str(candidate)
    raise ValueError('browser_unavailable')


def terminate_owned_tree(process):
    if process.poll() is not None:return
    if os.name=='nt':
        subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],capture_output=True,timeout=10,creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        try:os.killpg(process.pid,signal.SIGKILL)
        except ProcessLookupError:pass
    try:process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill();process.wait(timeout=5)


def fetch_wechat_browser(url):
    process=None
    profile=ROOT/'runtime_data/collector/wechat-browser-profiles'/uuid.uuid4().hex
    try:
        if any(p.is_symlink() or p.is_junction() for p in (profile,*profile.parents)):
            raise ValueError('browser_unavailable')
        profile.mkdir(parents=True)
        public_env={key:value for key,value in os.environ.items() if key.upper() in {'SYSTEMROOT','WINDIR','COMSPEC','PATHEXT','PATH','TEMP','TMP'}}
        process=subprocess.Popen(['node',str(ROOT/'scripts/read-wechat-page.mjs'),'--chrome',chrome_executable(),'--url',url,'--profile',str(profile)],cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8',creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0,start_new_session=os.name!='nt',env=public_env)
        try:stdout,_=process.communicate(timeout=65)
        except subprocess.TimeoutExpired:
            terminate_owned_tree(process)
            raise ValueError('browser_unavailable') from None
        payload=json.loads(stdout)
        code=payload.get('error_code')
        if code in {'wechat_verification_required','wechat_client_required','body_unavailable','browser_unavailable','response_too_large'}:
            raise ValueError(code)
        if process.returncode!=0 or not isinstance(payload.get('html'),str):raise ValueError('browser_unavailable')
        if len(payload['html'].encode('utf-8'))>2_000_000:raise ValueError('response_too_large')
        return payload['html']
    except ValueError:
        raise
    except Exception:
        raise ValueError('browser_unavailable') from None
    finally:
        if process is not None and process.poll() is None:terminate_owned_tree(process)
        # Only delete this UUID directory created under the verified project runtime.
        parent=(ROOT/'runtime_data/collector/wechat-browser-profiles').resolve()
        if profile.resolve().parent==parent and not profile.is_symlink() and not profile.is_junction():
            shutil.rmtree(profile,ignore_errors=True)
