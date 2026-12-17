"""Synthetic public HTTPS boundaries and conservative source identity checks."""
import gzip

import pytest

from app.importing.fetch import Budget, FetchError, FetchResult


CATALOG = {"known": {"id": "known", "name": "已知学院", "url": "https://known.example.edu/notices/"}}


def test_exact_catalog_name_is_verified_without_public_network():
    from app.subscriptions.probe import SourceProbe
    result = SourceProbe(CATALOG, fetcher=object())({"name": "已知学院", "url": ""})
    assert result["state"] == "verified" and result["source_id"] == "known"
    assert result["evidence"] == [{"url": "https://known.example.edu/notices/", "title": "已知学院"}]


def test_exact_catalog_url_strips_fragment_and_matches_without_network():
    from app.subscriptions.probe import SourceProbe
    result = SourceProbe(CATALOG, fetcher=object())({"name": "学院通知", "url": "https://KNOWN.example.edu/notices/#section"})
    assert result["state"] == "verified" and result["source_id"] == "known"


class Page:
    def __init__(self, html, url=None):
        self.html, self.url, self.calls = html, url, []

    def fetch(self, url, budget):
        self.calls.append(url)
        return FetchResult(self.url or url, self.html.encode(), "text/html; charset=utf-8")

    def read(self, url, budget):
        return self.fetch(url, budget)


@pytest.mark.parametrize("name", ["已知学院", "别的公众号"])
def test_arbitrary_article_on_catalog_hostname_is_not_verified(name):
    from app.subscriptions.probe import SourceProbe
    page = Page("<title>普通文章</title>")
    result = SourceProbe(CATALOG, fetcher=page)({"name": name, "url": "https://known.example.edu/article/123"})
    assert page.calls == ["https://known.example.edu/article/123"]
    assert result["state"] == "needs_review" and result["source_id"] is None


@pytest.mark.parametrize("publisher, expected", [("测试协会", "一致"), ("其他协会", "不一致")])
def test_wechat_publisher_check_does_not_claim_official_identity(publisher, expected):
    from app.subscriptions.probe import SourceProbe
    page = Page(f'<title>公开招募</title><a id="js_name">{publisher}</a><div id="js_content">通知</div>')
    result = SourceProbe({}, fetcher=page, browser_reader=page)({"name": "测试协会", "url": "https://mp.weixin.qq.com/s/synthetic"})
    assert result["state"] == "needs_review" and result["source_id"] is None
    assert expected in result["message"]
    assert result["evidence"][0]["title"] == "公开招募"


def test_unknown_name_performs_public_lookup_and_requests_direct_link():
    from app.subscriptions.probe import SourceProbe
    page = Page('<title>公开搜索</title><a href="https://example.org/">协会记录</a>')
    result = SourceProbe({}, fetcher=page)({"name": "任意协会", "url": ""})
    assert len(page.calls) == 1 and "query=" in page.calls[0]
    assert result["state"] == "needs_link" and result["source_id"] is None
    assert result["evidence"][0]["url"].startswith("https://weixin.sogou.com/")


def test_search_challenge_is_limited_and_never_left_pending():
    from app.subscriptions.probe import SourceProbe
    result = SourceProbe({}, fetcher=Page("<title>安全验证</title>请输入验证码"))({"name": "任意协会", "url": ""})
    assert result["state"] == "limited" and "链接" in result["message"]


@pytest.mark.parametrize("url, expected", [
    ("https://mp.weixin.qq.com/s/synthetic", "微信要求环境验证"),
    ("https://public.example.org/notices", "页面要求验证或限制访问"),
])
def test_supplied_link_challenge_explains_reading_block_without_asking_for_same_link(url, expected):
    from app.subscriptions.probe import SourceProbe
    page = Page("<h1>环境异常</h1>当前环境异常，完成验证后即可继续访问。")
    result = SourceProbe({}, fetcher=page, browser_reader=page)({"name": "测试协会", "url": url})
    assert result["state"] == "limited" and result["source_id"] is None
    assert "已收到" in result["message"] and expected in result["message"]
    assert "补充" not in result["message"]


def test_search_network_failure_returns_limited_without_exception_details():
    from app.subscriptions.probe import SourceProbe

    class Offline:
        def fetch(self, url, budget):
            raise OSError("private local path and credential must not escape")

    result = SourceProbe({}, fetcher=Offline())({"name": "任意协会", "url": ""})
    assert result["state"] == "limited"
    assert "credential" not in result["message"]


@pytest.mark.parametrize("addresses", [["127.0.0.1"], ["8.8.8.8", "10.0.0.1"], ["::1"], []])
def test_public_probe_rejects_every_private_or_mixed_dns_answer_before_transport(addresses):
    from app.subscriptions.probe import PublicSourceProbe

    def forbidden(*args):
        pytest.fail("private DNS must not reach transport")

    probe = PublicSourceProbe(resolver=lambda host: addresses, transport=forbidden)
    with pytest.raises(FetchError) as caught:
        probe.fetch("https://public.example.org/")
    assert caught.value.code == "private_address"


def test_redirect_revalidates_dns_even_on_same_hostname_and_pins_first_public_ip():
    from app.subscriptions.probe import PublicSourceProbe
    resolutions, requests = [], []

    def resolver(host):
        resolutions.append(host)
        return ["8.8.8.8"] if len(resolutions) == 1 else ["127.0.0.1"]

    def transport(url, ip, limit, timeout):
        requests.append((url, ip, limit, timeout))
        return 302, {"location": "/next"}, b""

    with pytest.raises(FetchError) as caught:
        PublicSourceProbe(resolver=resolver, transport=transport).fetch("https://public.example.org/#ignore")
    assert caught.value.code == "private_address"
    assert resolutions == ["public.example.org", "public.example.org"]
    assert len(requests) == 1 and requests[0][0] == "https://public.example.org/"
    assert requests[0][1] == "8.8.8.8"
    assert requests[0][2] <= 2 * 1024 * 1024 and 0 < requests[0][3] <= 20


@pytest.mark.parametrize("location", ["https://127.0.0.1/private", "http://public.example.org/plain"])
def test_redirect_to_private_literal_or_http_does_not_reach_second_transport(location):
    from app.subscriptions.probe import PublicSourceProbe
    calls = []

    def transport(url, ip, limit, timeout):
        calls.append(url)
        return 302, {"location": location}, b""

    with pytest.raises(FetchError):
        PublicSourceProbe(resolver=lambda host: ["8.8.8.8"], transport=transport).fetch("https://public.example.org/")
    assert len(calls) == 1


def test_public_probe_bounds_redirects_to_six_requests():
    from app.subscriptions.probe import PublicSourceProbe
    calls = []

    def transport(url, ip, limit, timeout):
        calls.append(url)
        return 302, {"location": "/again"}, b""

    with pytest.raises(FetchError) as caught:
        PublicSourceProbe(resolver=lambda host: ["8.8.8.8"], transport=transport).fetch("https://public.example.org/")
    assert caught.value.code == "redirect_limit" and len(calls) == 6


@pytest.mark.parametrize("content_type, content, encoding", [
    ("application/pdf", b"PDF", "identity"),
    ("text/html", b"a" * (2 * 1024 * 1024 + 1), "identity"),
    ("text/html", gzip.compress(b"a" * (2 * 1024 * 1024 + 1)), "gzip"),
])
def test_public_probe_rejects_binary_and_oversized_raw_or_decoded_content(content_type, content, encoding):
    from app.subscriptions.probe import PublicSourceProbe
    probe = PublicSourceProbe(resolver=lambda host: ["8.8.8.8"], transport=lambda *args: (
        200, {"content-type": content_type, "content-encoding": encoding}, content))
    with pytest.raises(FetchError):
        probe.fetch("https://public.example.org/")


def test_public_probe_reads_valid_compressed_public_html():
    from app.subscriptions.probe import PublicSourceProbe
    probe = PublicSourceProbe(resolver=lambda host: ["8.8.8.8"], transport=lambda *args: (
        200, {"content-type": "text/html", "content-encoding": "gzip"}, gzip.compress(b"<title>Public</title>")))
    result = probe.fetch("https://public.example.org/")
    assert result.content == b"<title>Public</title>" and result.url == "https://public.example.org/"


def test_public_probe_expired_budget_never_starts_dns_or_transport():
    from app.subscriptions.probe import PublicSourceProbe

    def forbidden(*args):
        pytest.fail("expired budget must not perform I/O")

    with pytest.raises(FetchError) as caught:
        PublicSourceProbe(resolver=forbidden, transport=forbidden).fetch(
            "https://public.example.org/", Budget(max_seconds=-1))
    assert caught.value.code == "time_limit"


def test_supplied_large_budget_cannot_relax_probe_aggregate_bytes():
    from app.subscriptions.probe import PublicSourceProbe
    calls = []

    def transport(url, ip, limit, timeout):
        calls.append(limit)
        return 302, {"location": "/again"}, b"a" * (1024 * 1024)

    with pytest.raises(FetchError):
        PublicSourceProbe(resolver=lambda host: ["8.8.8.8"], transport=transport).fetch(
            "https://public.example.org/", Budget(max_bytes=40 * 1024 * 1024))
    assert len(calls) <= 2


def test_supplied_large_time_budget_cannot_accept_response_after_probe_deadline(monkeypatch):
    import app.subscriptions.probe as probe_module
    clock = [0.0]
    monkeypatch.setattr(probe_module.time, "monotonic", lambda: clock[0])

    def transport(*args):
        clock[0] = 21.0
        return 200, {"content-type": "text/html"}, b"<title>late</title>"

    with pytest.raises(FetchError) as caught:
        probe_module.PublicSourceProbe(resolver=lambda host: ["8.8.8.8"], transport=transport).fetch(
            "https://public.example.org/", Budget(max_seconds=90, started=0.0))
    assert caught.value.code == "time_limit"


def test_wechat_verification_reuses_existing_public_browser_instead_of_plain_http(monkeypatch):
    from app.importing.shared_browser import SharedPublicBrowser
    import app.importing.shared_browser as shared
    from app.subscriptions.probe import SourceProbe

    html = '<h1>公开招募</h1><a id="js_name">测试协会</a><div id="js_content">活动报名通知</div>'
    monkeypatch.setattr(shared, 'fetch_wechat_browser', lambda url: html)

    class PlainHttpBlocked:
        def fetch(self, url, budget):
            raise FetchError('http_failed', 'HTTP requires validation')

    result = SourceProbe({}, fetcher=PlainHttpBlocked(), browser_reader=SharedPublicBrowser())({
        'name': '测试协会', 'url': 'https://mp.weixin.qq.com/s/synthetic'})
    assert result['state'] == 'needs_review' and result['source_id'] is None
    assert '一致' in result['message']
    assert result['evidence'] == [{'url': 'https://mp.weixin.qq.com/s/synthetic', 'title': '公开招募'}]


def test_wechat_browser_challenge_keeps_honest_limited_result(monkeypatch):
    import app.importing.shared_browser as shared
    from app.subscriptions.probe import SourceProbe

    def challenge(url):
        raise ValueError('wechat_verification_required')

    monkeypatch.setattr(shared, 'fetch_wechat_browser', challenge)
    result = SourceProbe({})({'name': '测试协会', 'url': 'https://mp.weixin.qq.com/s/synthetic'})
    assert result['state'] == 'limited' and result['source_id'] is None
    assert '独立浏览器' in result['message'] and '验证' in result['message']
    assert '补充' not in result['message']
