"""Disposable public WeChat document reader, without account state or page JS.

This is a browser containment layer, not an OS egress sandbox. HTTP resources
continue through BoundedFetcher; browser DOM extraction has separate limits.
"""
from dataclasses import dataclass
import base64
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
from urllib.parse import urlsplit
import uuid

from .fetch import FetchError, FetchResult, public_ip, resolve, safe_url

MAX_CAPTURE = 2 * 1024 * 1024
MAX_OUTPUT = MAX_CAPTURE * 6 + 65536
_slots = threading.BoundedSemaphore(1)


@dataclass
class BrowserCapture(FetchResult):
    title: str = ""
    author: str = ""
    published_at: str = ""


def article_url(url):
    url = safe_url(url)
    parsed = urlsplit(url)
    return parsed.hostname == "mp.weixin.qq.com" and (parsed.path == "/s" or parsed.path.startswith("/s/"))


def configured_binary(env_name, relative):
    configured = os.environ.get(env_name)
    if configured:
        path = Path(configured)
        return path if path.is_absolute() and path.is_file() else None
    # Only fixed paths under this checkout or an enclosing repository .tools.
    for root in Path(__file__).resolve().parents:
        candidate = root / relative
        if candidate.is_file():
            return candidate
    return None


class PublicWechatBrowser:
    def __init__(self, *, resolver=resolve):
        self.resolver = resolver

    def read(self, url, budget):
        url = safe_url(url)
        if not article_url(url):
            raise FetchError("url_blocked", "自动浏览器仅支持公开微信公众号文章链接")
        binary = configured_binary("CAMPUSPILOT_BROWSER_READER_BINARY", ".tools/browser/node_modules/@agent-browser/cli-win32-x64-msvc/bin/agent-browser.exe")
        chrome = configured_binary("CAMPUSPILOT_BROWSER_EXECUTABLE", ".tools/browser/chrome/chrome.exe")
        if not binary or not chrome:
            raise FetchError("browser_unavailable", "自动浏览器尚未配置，未取得公开文章正文")
        budget.check()
        if not _slots.acquire(timeout=min(15, max(0, budget.started + budget.max_seconds - time.monotonic()))):
            raise FetchError("browser_busy", "自动浏览器正在读取另一篇公开文章，请稍后重试")
        try:
            budget.check()
            addresses = self.resolver("mp.weixin.qq.com")
            if not addresses or any(not public_ip(ip) for ip in addresses):
                raise FetchError("private_address", "文章域名解析为非公开地址，已拒绝浏览器读取")
            # Use one validated IPv4 address; no DNS re-resolution on redirects.
            ip = next((ip for ip in addresses if ":" not in ip), None)
            if not ip:
                raise FetchError("browser_unavailable", "自动浏览器当前需要公开IPv4地址")
            return self._capture(url, ip, binary, chrome, budget)
        finally:
            _slots.release()

    def _capture(self, url, ip, binary, chrome, budget):
        deadline = min(budget.started + budget.max_seconds, time.monotonic() + 40)
        identity = "public-article-" + uuid.uuid4().hex
        with tempfile.TemporaryDirectory(prefix="campuspilot-browser-") as directory:
            folder = Path(directory)
            config = folder / "config.json"
            config.write_text("{}", encoding="utf-8")
            # No proxy settings, API keys, auth providers, global configs or
            # personal profiles are inherited by the CLI or Chromium.
            allowed_env = {"SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "PATH"}
            env = {key: value for key, value in os.environ.items() if key.upper() in allowed_env}
            env.update({"HOME": directory, "USERPROFILE": directory, "APPDATA": directory,
                        "LOCALAPPDATA": directory, "TEMP": directory, "TMP": directory,
                        "AGENT_BROWSER_NO_VERSION_CHECK": "1", "AGENT_BROWSER_DEFAULT_TIMEOUT": "12000",
                        "AGENT_BROWSER_IDLE_TIMEOUT_MS": "10000", "AGENT_BROWSER_AUTOSAVE_INTERVAL_MS": "0"})
            args = "\n".join([
                "--no-proxy-server", "--disable-background-networking", "--disable-component-update",
                "--disable-sync", "--disable-quic", "--disable-extensions", "--disable-default-apps",
                "--blink-settings=scriptEnabled=false", "--disable-features=ServiceWorker,Prerender2,SpeculationRules",
                f"--host-resolver-rules=MAP mp.weixin.qq.com {ip}, MAP * ~NOTFOUND",
            ])
            prefix = [str(binary), "--session", identity, "--namespace", identity,
                      "--config", str(config), "--executable-path", str(chrome),
                      "--allowed-domains", "mp.weixin.qq.com", "--args", args, "--json"]

            def command(parts, *, cleanup=False):
                remaining = 5 if cleanup else min(14, deadline - time.monotonic())
                if remaining <= 0:
                    raise FetchError("browser_timeout", "自动浏览器读取达到时限")
                # File-backed output avoids an unbounded subprocess pipe buffer.
                with tempfile.TemporaryFile(dir=directory) as output:
                    try:
                        completed = subprocess.run(prefix + parts, cwd=directory, env=env,
                                                   stdin=subprocess.DEVNULL, stdout=output,
                                                   stderr=subprocess.DEVNULL, timeout=remaining,
                                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=False)
                    except (OSError, subprocess.TimeoutExpired):
                        raise FetchError("browser_timeout", "自动浏览器读取失败或超时") from None
                    output.seek(0)
                    raw = output.read(MAX_OUTPUT + 1)
                if len(raw) > MAX_OUTPUT:
                    raise FetchError("browser_output_limit", "自动浏览器返回内容超过上限")
                try:
                    value = json.loads(raw)
                except (ValueError, UnicodeError):
                    raise FetchError("browser_failed", "自动浏览器未返回有效读取结果") from None
                if completed.returncode or not value.get("success"):
                    raise FetchError("browser_failed", "自动浏览器未能完成公开页面读取")
                return value.get("data", {})

            try:
                # No page scripts, downloads, images, video, fonts or
                # background fetches. Only document GET navigation is needed.
                command(["network", "route", "**/*", "--abort", "--resource-type",
                         "script,stylesheet,image,media,font,xhr,fetch,websocket,eventsource,manifest,other"])
                budget.request()
                try:
                    command(["open", url])
                except FetchError:
                    # Navigation can report EOF after the document committed.
                    # Inspect the actual DOM before deciding the article failed.
                    pass
                script = """(() => {
                  const body = document.querySelector('#js_content');
                  const text = s => (document.querySelector(s)?.textContent || '').trim();
                  const html = body ? body.outerHTML : document.body?.innerHTML || '';
                  if (html.length > 2097152) throw new Error('capture limit');
                  return {url:location.href, html, title:text('#activity-name') || document.title,
                          author:text('#js_name') || text('#js_author_name'), published_at:text('#publish_time')};
                })()"""
                captured = command(["eval", "-b", base64.b64encode(script.encode()).decode()]).get("result")
                if not isinstance(captured, dict) or not isinstance(captured.get("html"), str):
                    raise FetchError("browser_failed", "自动浏览器未返回公开文章正文")
                final_url = safe_url(captured.get("url"))
                if not article_url(final_url):
                    raise FetchError("browser_challenge", "来源要求访问验证或离开了公开文章页面")
                content = captured["html"].encode("utf-8")
                if len(content) > min(MAX_CAPTURE, budget.max_file):
                    raise FetchError("browser_output_limit", "公开文章正文超过浏览器读取上限")
                budget.consume(len(content))
                metadata = {key: str(captured.get(key, ""))[:1000] for key in ("title", "author", "published_at")}
                return BrowserCapture(final_url, content, "text/html", **metadata)
            finally:
                try:
                    command(["close"], cleanup=True)
                except FetchError:
                    # A short idle timeout provides a secondary cleanup bound.
                    pass
