"""Automatic public article fallback; no browser/network is required for these tests."""
import pytest

from app.importing.fetch import FetchError, FetchResult
from app.importing.service import ImportService


ARTICLE = "https://mp.weixin.qq.com/s/public-notice"
IMAGE = "https://mmbiz.qpic.cn/mmbiz_png/original/0?wx_fmt=png"


def own_subprocess(monkeypatch, module, **overrides):
    """Replace only this module's own subprocess reference, not the shared module.

    Patching ``module.subprocess.<name>`` mutates the interpreter-wide module, so any
    unrelated caller (including sitecustomize's delete guard) is affected too.
    """
    import subprocess as real
    import types
    proxy = types.SimpleNamespace(**{n: getattr(real, n) for n in dir(real) if not n.startswith("_")})
    for name, value in overrides.items():
        setattr(proxy, name, value)
    monkeypatch.setattr(module, "subprocess", proxy)
    return proxy


class HTTPFixture:
    def __init__(self, content=b"Please complete captcha", error=None):
        self.content, self.error = content, error

    def fetch(self, url, budget):
        if url == IMAGE:
            return FetchResult(url, b"PNG", "image/png")
        if self.error:
            raise self.error
        return FetchResult(url, self.content, "text/html")


class BrowserFixture:
    def __init__(self, html=None, error=None):
        self.html, self.error, self.calls = html, error, []

    def read(self, url, budget):
        from app.importing.browser import BrowserCapture
        self.calls.append(url)
        if self.error:
            raise self.error
        return BrowserCapture(url=url, content=self.html.encode(), content_type="text/html",
                              title="长跑活动通知", author="中山大学体育部", published_at="2026年11月25日")


def run(tmp_path, http, browser, url=ARTICLE):
    service = ImportService(tmp_path / "imports", fetcher=http, browser_reader=browser)
    report = service.create(url)
    service.run(report.id)
    return service.get(report.id)


def test_browser_fallback_feeds_shared_body_and_original_resources(tmp_path):
    browser = BrowserFixture('<div id="js_content">报名截止2026年11月30日<img data-src="' + IMAGE + '"><mp-video vid="123"></mp-video></div>')
    report = run(tmp_path, HTTPFixture(), browser)
    assert report.body.status == "read"
    assert report.body.acquisition_method == "automated_public_browser"
    assert report.body.title == "长跑活动通知"
    assert report.body.author == "中山大学体育部"
    assert report.body.published_at == "2026年11月25日"
    assert report.resources[0].url == IMAGE
    assert report.resources[0].read_state == "fetched"
    assert report.resources[1].kind == "video" and report.resources[1].gap is None
    assert report.date_claims[0].date == "2026-11-30"
    assert report.full_read_verified is False
    assert any("自动浏览器" in note for note in report.notes)


@pytest.mark.parametrize("http", [HTTPFixture(b"<body>no article</body>"), HTTPFixture(error=FetchError("fetch_failed", "failed"))])
def test_automatic_reader_recovers_missing_body_or_http_failure(tmp_path, http):
    report = run(tmp_path, http, BrowserFixture('<div id="js_content">通知报名</div>'))
    assert report.body.status == "read"


@pytest.mark.parametrize("html,status,code", [
    ("<body>环境异常，请完成验证码</body>", "blocked", "access_challenge"),
    ("<body>Article removed</body>", "failed", "body_unavailable"),
])
def test_browser_challenge_and_missing_body_never_claim_read(tmp_path, html, status, code):
    report = run(tmp_path, HTTPFixture(), BrowserFixture(html))
    assert report.body.status == status
    assert any(gap.code == code for gap in report.gaps)
    assert report.coverage_status == "body_unavailable"


def test_unavailable_reader_keeps_truthful_gap(tmp_path):
    report = run(tmp_path, HTTPFixture(), BrowserFixture(error=FetchError("browser_unavailable", "自动浏览器未配置")))
    assert report.body.status == "blocked"
    assert any(gap.code == "browser_unavailable" for gap in report.gaps)


def test_unrelated_or_unsafe_urls_do_not_invoke_browser(tmp_path):
    browser = BrowserFixture('<div id="js_content">notice</div>')
    report = run(tmp_path, HTTPFixture(), browser, "https://www.sysu.edu.cn/a")
    assert report.body.status == "blocked"
    assert browser.calls == []
    service = ImportService(tmp_path / "other", browser_reader=browser)
    with pytest.raises(FetchError):
        service.create("https://mp.weixin.qq.com@127.0.0.1/s/a")
    assert browser.calls == []


def test_working_http_article_never_launches_browser(tmp_path):
    browser = BrowserFixture(error=AssertionError("unnecessary browser"))
    report = run(tmp_path, HTTPFixture(b'<div id="js_content">Notice</div>'), browser)
    assert report.body.status == "read"
    assert report.body.acquisition_method == "bounded_http"
    assert browser.calls == []


def test_words_about_captcha_inside_article_are_not_an_access_challenge(tmp_path):
    report = run(tmp_path, HTTPFixture('<div id="js_content">报名时输入验证码</div>'.encode()), BrowserFixture())
    assert report.body.status == "read"


@pytest.mark.parametrize("url", ["https://127.0.0.1/s/a", "https://mp.weixin.qq.com@127.0.0.1/s/a", "https://www.sysu.edu.cn/a"])
def test_browser_adapter_rejects_unsafe_or_nonarticle_url_before_launch(url):
    from app.importing.browser import PublicWechatBrowser
    from app.importing.fetch import Budget
    with pytest.raises(FetchError) as caught:
        PublicWechatBrowser().read(url, Budget())
    assert caught.value.code == "url_blocked"


def test_browser_adapter_rejects_private_dns_before_launch(monkeypatch):
    import app.importing.browser as reader
    from app.importing.fetch import Budget
    monkeypatch.setattr(reader, "configured_binary", lambda *args: __file__)
    with pytest.raises(FetchError) as caught:
        reader.PublicWechatBrowser(resolver=lambda host: ["127.0.0.1"]).read(ARTICLE, Budget())
    assert caught.value.code == "private_address"


def test_unconfigured_automatic_reader_is_explicit(monkeypatch):
    import app.importing.browser as reader
    from app.importing.fetch import Budget
    monkeypatch.setattr(reader, "configured_binary", lambda *args: None)
    with pytest.raises(FetchError) as caught:
        reader.PublicWechatBrowser().read(ARTICLE, Budget())
    assert caught.value.code == "browser_unavailable"


def test_reader_recovers_committed_dom_after_navigation_eof_and_tears_down(monkeypatch, tmp_path):
    """Catch dropping real DOM just because the navigation transport reports EOF."""
    import json
    import subprocess
    import app.importing.browser as reader
    from app.importing.fetch import Budget
    monkeypatch.setattr(reader.tempfile, "tempdir", str(tmp_path))
    monkeypatch.setenv("OPENAI_API_KEY", "test-secret-must-not-be-inherited")
    monkeypatch.setenv("HTTPS_PROXY", "https://proxy.invalid")
    steps = []

    def process(argv, **kwargs):
        # Check the process boundary, not a fake article parser.
        assert "OPENAI_API_KEY" not in kwargs["env"]
        assert "HTTPS_PROXY" not in kwargs["env"]
        assert "--allowed-domains" in argv and "mp.weixin.qq.com" in argv
        assert "--blink-settings=scriptEnabled=false" in argv[argv.index("--args") + 1]
        assert "MAP mp.weixin.qq.com 8.8.8.8, MAP * ~NOTFOUND" in argv[argv.index("--args") + 1]
        parts = argv[argv.index("--json") + 1:]
        steps.append(parts)
        if parts == ["open", "about:blank"]:
            kwargs["stdout"].write(b'{"success":false,"error":"No hostname in URL: about:blank"}')
            return subprocess.CompletedProcess(argv, 1)
        if parts == ["open", ARTICLE]:
            payload, code = {"success": False, "error": "EOF"}, 1
        elif parts[0] == "eval":
            payload, code = {"success": True, "data": {"result": {
                "url": ARTICLE, "html": '<div id="js_content">Notice</div>',
                "title": "Activity", "author": "Public publisher", "published_at": "2026年11月25日",
            }}}, 0
        else:
            payload, code = {"success": True, "data": {}}, 0
        kwargs["stdout"].write(json.dumps(payload).encode())
        return subprocess.CompletedProcess(argv, code)

    own_subprocess(monkeypatch, reader, run=process)
    capture = reader.PublicWechatBrowser()._capture(ARTICLE, "8.8.8.8", __file__, __file__, Budget())
    assert capture.content == b'<div id="js_content">Notice</div>'
    assert capture.title == "Activity"
    assert steps[-1] == ["close"]
    assert steps[0][:4] == ["network", "route", "**/*", "--abort"]


def test_browser_adapter_rejects_postnavigation_external_url_and_closes(monkeypatch, tmp_path):
    import json
    import subprocess
    import app.importing.browser as reader
    from app.importing.fetch import Budget
    monkeypatch.setattr(reader.tempfile, "tempdir", str(tmp_path))
    commands = []

    def process(argv, **kwargs):
        parts = argv[argv.index("--json") + 1:]
        commands.append(parts)
        data = {"result": {"url": "https://127.0.0.1/private", "html": "private"}} if parts[0] == "eval" else {}
        kwargs["stdout"].write(json.dumps({"success": True, "data": data}).encode())
        return subprocess.CompletedProcess(argv, 0)

    own_subprocess(monkeypatch, reader, run=process)
    with pytest.raises(FetchError) as caught:
        reader.PublicWechatBrowser()._capture(ARTICLE, "8.8.8.8", __file__, __file__, Budget())
    assert caught.value.code == "url_blocked"
    assert commands[-1] == ["close"]


def test_second_import_waits_for_disposable_browser_slot(monkeypatch):
    """Two accepted imports must not make the second fail immediately as busy."""
    import threading
    from concurrent.futures import ThreadPoolExecutor
    import app.importing.browser as reader
    from app.importing.fetch import Budget
    entered, release = threading.Event(), threading.Event()
    monkeypatch.setattr(reader, "configured_binary", lambda *args: __file__)
    monkeypatch.setattr(reader, "_slots", threading.BoundedSemaphore(1))
    calls = []

    def capture(*args):
        calls.append(True)
        if len(calls) == 1:
            entered.set()
            assert release.wait(2)
        return reader.BrowserCapture(ARTICLE, b"notice", "text/html")

    browser = reader.PublicWechatBrowser(resolver=lambda host: ["8.8.8.8"])
    monkeypatch.setattr(browser, "_capture", capture)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(browser.read, ARTICLE, Budget())
        assert entered.wait(1)
        second = pool.submit(browser.read, ARTICLE, Budget())
        threading.Timer(0.05, release.set).start()
        assert first.result(timeout=2).content == b"notice"
        assert second.result(timeout=2).content == b"notice"
