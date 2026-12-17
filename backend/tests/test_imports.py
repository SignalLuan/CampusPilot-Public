import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest

from app.main import create_app
from conftest import ASGIClient

URL = 'https://www.sysu.edu.cn/news/test.htm'


def client(tmp_path, fetcher, reviews=None):
    return ASGIClient(create_app(import_root=tmp_path / 'imports', import_fetcher=fetcher,
                                 import_reviews=reviews or {'schema_version': 1, 'sources': []}))


class FixtureFetch:
    def __init__(self, documents):
        self.documents = documents
        self.calls = []

    def fetch(self, url, budget):
        from app.importing.fetch import FetchResult, FetchError
        self.calls.append(url)
        value = self.documents.get(url)
        if value is None:
            raise FetchError('fetch_failed', '公开资源读取失败')
        content, kind = value
        budget.consume(len(content))
        return FetchResult(url, content, kind)


def test_post_runs_inventory_and_get_reads_saved_report(tmp_path):
    html = b'<div id="js_content">Notice<img src="/poster.png"><a href="/rules.doc">Rules</a><a href="https://outside.example/a">Form</a></div>'
    fixture = FixtureFetch({URL: (html, 'text/html'), 'https://www.sysu.edu.cn/poster.png': (b'PNG', 'image/png'), 'https://www.sysu.edu.cn/rules.doc': (b'DOC', 'application/msword')})
    api = client(tmp_path, fixture)
    result = api.post('/api/v1/imports', json={'url': URL}, headers={'host': '127.0.0.1:8110'})
    assert result.status_code == 202, result.text
    assert result.json()['status'] == 'queued'
    report = api.get('/api/v1/imports/' + result.json()['id']).json()
    assert report['status'] == 'finished'
    assert report['body']['status'] == 'read'
    states = {r['kind']: r['read_state'] for r in report['resources']}
    assert states['image'] == 'fetched'
    assert states['doc'] == 'unsupported'
    assert 'blocked' in states.values()
    assert report['coverage_status'] == 'needs_review'
    assert report['full_read_verified'] is False
    saved = json.loads(next((tmp_path / 'imports').glob('*.json')).read_text(encoding='utf-8'))
    assert saved['created_seq'] == 1  # Persisted so queue recovery does not depend on timestamps.
    assert saved == report
    assert len(fixture.calls) == 3


def test_missing_body_and_challenge_are_not_read(tmp_path):
    api = client(tmp_path, FixtureFetch({URL: (b'<body>Please complete captcha</body>', 'text/html')}))
    response = api.post('/api/v1/imports', json={'url': URL}, headers={'host': 'localhost:8110'})
    report = api.get('/api/v1/imports/' + response.json()['id']).json()
    assert report['coverage_status'] == 'body_unavailable'
    assert report['body']['status'] != 'read'


@pytest.mark.parametrize('url', ['http://www.sysu.edu.cn/a', 'https://127.0.0.1/a', 'https://www.sysu.edu.cn.evil.test/a', 'https://user:pass@www.sysu.edu.cn/a', 'https://www.sysu.edu.cn:444/a', 'file:///tmp/a'])
def test_rejects_unsafe_input_without_fetch(tmp_path, url):
    fixture = FixtureFetch({})
    response = client(tmp_path, fixture).post('/api/v1/imports', json={'url': url}, headers={'host': 'localhost:8110'})
    assert response.status_code == 422
    assert fixture.calls == []


@pytest.mark.parametrize('headers', [{'host': 'evil.test'}, {'host': 'localhost:8110', 'origin': 'https://evil.test'}, {'host': 'localhost:8110', 'origin': 'null'}])
def test_post_rejects_untrusted_browser_context(tmp_path, headers):
    fixture = FixtureFetch({})
    assert client(tmp_path, fixture).post('/api/v1/imports', json={'url': URL}, headers=headers).status_code == 403
    assert not fixture.calls


def test_local_proxy_server_hop_supports_custom_ports_without_widening_browser_trust(tmp_path):
    fixture = FixtureFetch({URL: (b'<div id="js_content">Notice</div>', 'text/html')})
    api = client(tmp_path, fixture)
    denied = api.post('/api/v1/imports', json={'url': URL},
        headers={'host':'127.0.0.1:8000','origin':'http://127.0.0.1:3110'})
    assert denied.status_code == 403
    assert not fixture.calls
    # After discovering legacy mode, Next uses the server hop without Origin.
    result = api.post('/api/v1/imports', json={'url': URL}, headers={'host':'127.0.0.1:8157'})
    assert result.status_code == 202, result.text
    assert fixture.calls == [URL]


def test_restart_preserves_unstarted_queue_and_ids_are_not_paths(tmp_path):
    from app.importing.service import ImportService
    first = ImportService(tmp_path / 'imports', fetcher=FixtureFetch({}))
    queued = first.create(URL)
    second = ImportService(tmp_path / 'imports', fetcher=FixtureFetch({}))
    assert second.get(queued.id).status == 'queued'
    assert second.get('../secret') is None


def test_hash_bound_review_drift_keeps_media_unread(tmp_path):
    image_url = 'https://www.sysu.edu.cn/poster.png'
    reviews = {'schema_version': 1, 'sources': [{'source_url': URL, 'classification': 'historical_report', 'body_text_sha256': None, 'resources': [{'url': image_url, 'archive_member': None, 'sha256': hashlib.sha256(b'OLD').hexdigest(), 'status': 'reviewed', 'method': 'manual', 'scope': 'photo', 'checked_at': '2026-11-26', 'pages_total': None, 'pages_read': None, 'notes': []}], 'date_claims': [], 'notes': []}]}
    api = client(tmp_path, FixtureFetch({URL: (b'<div id="js_content">Notice<img src="/poster.png"></div>', 'text/html'), image_url: (b'NEW', 'image/png')}), reviews)
    response = api.post('/api/v1/imports', json={'url': URL}, headers={'host': 'localhost'})
    report = api.get('/api/v1/imports/' + response.json()['id']).json()
    assert report['classification'] == 'historical_report'
    assert report['resources'][0]['read_state'] == 'fetched'
    assert any(g['code'] == 'review_hash_changed' for g in report['gaps'])


def test_archive_traversal_is_blocked_and_text_member_checked(tmp_path):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, 'w') as out:
        out.writestr('../escape.txt', 'unsafe')
        out.writestr('rules.txt', '校内提交截止2027年1月25日')
    api = client(tmp_path, FixtureFetch({URL: ('<div id="js_content">校内提交截止2027年1月22日<a href="/rules.zip">附件</a></div>'.encode(), 'text/html'), 'https://www.sysu.edu.cn/rules.zip': (archive.getvalue(), 'application/zip')}))
    response = api.post('/api/v1/imports', json={'url': URL}, headers={'host': 'localhost'})
    report = api.get('/api/v1/imports/' + response.json()['id']).json()
    assert any(r['read_state'] == 'blocked' and r['archive_member'] == '../escape.txt' for r in report['resources'])
    assert report['date_conflicts'][0]['kind'] == 'campus_submission'
    assert len(report['date_conflicts'][0]['claims']) == 2
    assert not (tmp_path / 'escape.txt').exists()


def test_date_purposes_and_yearless_values_are_separate():
    from app.importing.dates import extract_dates, conflicts
    claims = extract_dates('校内提交截止2027年1月22日\n赛事报名截止2027年1月25日\n活动时间1月26日', URL, None, 'body')
    assert len(claims) == 3
    assert claims[-1].date is None
    assert conflicts(claims) == []


def test_bounded_fetch_revalidates_redirect_and_private_dns():
    from app.importing.fetch import BoundedFetcher, Budget, FetchError
    fetcher = BoundedFetcher(resolver=lambda host: ['127.0.0.1'])
    with pytest.raises(FetchError, match='公开'):
        fetcher.fetch(URL, Budget())
    calls = []
    def transport(url, ip, limit, timeout):
        calls.append(url)
        return 302, {'location': 'https://127.0.0.1/secret'}, b''
    fetcher = BoundedFetcher(resolver=lambda host: ['8.8.8.8'], transport=transport)
    with pytest.raises(FetchError):
        fetcher.fetch(URL, Budget())
    assert calls == [URL]


def test_byte_and_request_limits():
    from app.importing.fetch import Budget, FetchError
    with pytest.raises(FetchError):
        Budget(max_bytes=2).consume(3)
    budget = Budget(max_requests=1)
    budget.request()
    with pytest.raises(FetchError):
        budget.request()

def test_native_archive_reader_reads_members_without_unpacking(tmp_path):
    from app.importing.archives import native_members
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, 'w') as out:
        out.writestr('rules.txt', 'plain text')
    members = list(native_members(archive.getvalue()))
    assert [(item.name, item.content) for item in members] == [('rules.txt', b'plain text')]
    assert not (tmp_path / 'rules.txt').exists()


def test_resource_ids_bind_url_and_archive_member():
    from app.importing.service import resource_id
    assert resource_id(URL, 'a.pdf') == resource_id(URL, 'a.pdf')
    assert resource_id(URL, 'a.pdf') != resource_id(URL, 'b.pdf')


def test_partial_doc_review_keeps_gap_and_binds_claim(tmp_path):
    from app.importing.service import resource_id
    doc = 'https://www.sysu.edu.cn/rules.doc'
    claim = {'kind': 'campus_submission', 'label': 'campus submission', 'raw_text': '2027-01-25', 'date': '2027-01-25', 'source_url': doc, 'resource_id': resource_id(doc), 'source_location': 'DOC full text'}
    reviews = {'schema_version': 1, 'sources': [{'source_url': URL, 'resources': [{'url': doc, 'archive_member': None, 'sha256': hashlib.sha256(b'DOC').hexdigest(), 'status': 'reviewed', 'method': 'ai_text_review', 'scope': 'Text reviewed; visual layout not verified', 'pages_total': None, 'pages_read': None}], 'date_claims': [claim]}]}
    api = client(tmp_path, FixtureFetch({URL: (b'<div id="js_content">Notice<a href="/rules.doc">Rules</a></div>', 'text/html'), doc: (b'DOC', 'application/msword')}), reviews)
    response = api.post('/api/v1/imports', json={'url': URL}, headers={'host': 'localhost'})
    report = api.get('/api/v1/imports/' + response.json()['id']).json()
    assert report['resources'][0]['read_state'] == 'unsupported'
    assert report['resources'][0]['review_method'] == 'ai_text_review'
    assert report['resources'][0]['gap']
    assert report['date_claims'] == [claim]


def test_latest_inspection_without_refetch(public_data, tmp_path):
    public_data.add()
    application = create_app(data_root=public_data.data_root, import_root=tmp_path / 'imports', import_fetcher=FixtureFetch({}))
    api = ASGIClient(application)
    assert 'inspection' not in api.get('/api/v1/opportunities/synthetic_001').json()['source']
    from app.importing.models import ImportReport
    report = ImportReport(id='a'*32, status='finished', source_url='https://example.edu.cn/public/notice', created_at='2026-01-01T00:00:00Z', updated_at='2026-01-01T00:00:00Z')
    application.state.import_service._save(report)
    assert api.get('/api/v1/opportunities/synthetic_001').json()['source']['inspection']['id'] == 'a'*32


def test_pdf_text_is_not_visual_review(tmp_path):
    from pypdf import PdfWriter
    pdf = io.BytesIO()
    writer = PdfWriter(); writer.add_blank_page(width=100, height=100); writer.write(pdf)
    resource = 'https://www.sysu.edu.cn/rules.pdf'
    api = client(tmp_path, FixtureFetch({URL: (b'<div id="js_content">Notice<a href="/rules.pdf">Rules</a></div>', 'text/html'), resource: (pdf.getvalue(), 'application/pdf')}))
    response = api.post('/api/v1/imports', json={'url': URL}, headers={'host': 'localhost'})
    report = api.get('/api/v1/imports/' + response.json()['id']).json()
    item = report['resources'][0]
    assert item['read_state'] == 'text_extracted'
    assert item['pages_total'] == 1 and item['pages_read'] == 0
    assert item['gap']


def test_concurrency_limit_reserves_queued_jobs(tmp_path):
    from app.importing.service import ImportService
    from app.importing.fetch import FetchError
    service = ImportService(tmp_path / 'imports', fetcher=FixtureFetch({}))
    service.create(URL); service.create(URL)
    with pytest.raises(FetchError):
        service.create(URL)


def test_response_limit_and_safe_redirect():
    from app.importing.fetch import BoundedFetcher, Budget, FetchError
    def transport(url, ip, limit, timeout):
        if url == URL:
            return 302, {'location': '/final'}, b''
        return 200, {'content-type': 'text/html'}, b'abcd'
    fetcher = BoundedFetcher(resolver=lambda host: ['8.8.8.8'], transport=transport)
    assert fetcher.fetch(URL, Budget()).url == 'https://www.sysu.edu.cn/final'
    with pytest.raises(FetchError):
        fetcher.fetch(URL, Budget(max_file=3))


def test_date_timezone_difference_does_not_create_false_conflict():
    from app.importing.dates import extract_dates, conflicts
    claims = extract_dates('比赛时间2025年1月24日北京时间\n比赛时间2025年1月23日美国东部时间', URL, None, 'body')
    assert conflicts(claims) == []


def test_rejects_plain_text_json(tmp_path):
    response = client(tmp_path, FixtureFetch({})).post('/api/v1/imports', content=json.dumps({'url': URL}), headers={'host': 'localhost', 'content-type': 'text/plain'})
    assert response.status_code == 415
    assert not (tmp_path / 'imports').exists()


@pytest.mark.parametrize('ip', ['224.0.0.1', 'ff02::1', '0.0.0.0', '192.168.1.1', '::1', '169.254.169.254'])
def test_nonpublic_dns_never_reaches_transport(ip):
    from app.importing.fetch import BoundedFetcher, Budget, FetchError
    calls = []
    fetcher = BoundedFetcher(resolver=lambda host: [ip], transport=lambda *args: calls.append(args))
    with pytest.raises(FetchError):
        fetcher.fetch(URL, Budget())
    assert not calls


def test_event_range_does_not_conflict_and_competition_start_can():
    from app.importing.dates import extract_dates, conflicts
    from app.importing.models import DateClaim
    assert conflicts(extract_dates('活动时间2027年1月22日至2027年1月25日', URL, None, 'body')) == []
    base = dict(kind='competition_start', label='start EST', raw_text='source excerpt', source_url=URL, resource_id=None, source_location='pdf')
    assert len(conflicts([DateClaim(**base, date='2025-01-23'), DateClaim(**base, date='2025-01-27')])) == 1


def test_challenge_redirect_never_reuses_body(tmp_path):
    from app.importing.fetch import FetchResult
    class Challenge:
        def fetch(self, url, budget):
            return FetchResult('https://mp.weixin.qq.com/mp/wappoc_appmsgcaptcha', b'<div id="js_content">Notice</div>', 'text/html')
    api = client(tmp_path, Challenge())
    response = api.post('/api/v1/imports', json={'url': URL}, headers={'host': 'localhost'})
    report = api.get('/api/v1/imports/' + response.json()['id']).json()
    assert report['body']['status'] == 'blocked'
    assert report['body']['text'] == ''
    assert report['coverage_status'] == 'body_unavailable'


def test_resource_limit_reports_omission_and_deduplicates(tmp_path):
    html = '<div id="js_content">Notice' + ''.join('<img src="/i%d.png">' % n for n in range(105)) + '<img src="/i0.png"></div>'
    api = client(tmp_path, FixtureFetch({URL: (html.encode(), 'text/html')}))
    response = api.post('/api/v1/imports', json={'url': URL}, headers={'host': 'localhost'})
    report = api.get('/api/v1/imports/' + response.json()['id']).json()
    assert len(report['resources']) == 100
    assert any(g['code'] == 'resource_limit' for g in report['gaps'])


def test_current_pdf_hash_receipt_clears_visual_gap(tmp_path):
    from pypdf import PdfWriter
    pdf = io.BytesIO(); writer = PdfWriter(); writer.add_blank_page(width=100, height=100); writer.write(pdf)
    url = 'https://www.sysu.edu.cn/rules.pdf'
    reviews = {'schema_version': 1, 'sources': [{'source_url': URL, 'resources': [{'url': url, 'archive_member': None, 'sha256': hashlib.sha256(pdf.getvalue()).hexdigest(), 'status': 'reviewed', 'method': 'manual_all_pages_visual', 'scope': 'Every page rendered and checked', 'pages_total': 1, 'pages_read': 1}], 'date_claims': []}]}
    api = client(tmp_path, FixtureFetch({URL: (b'<div id="js_content">Notice<a href="/rules.pdf">Rules</a></div>', 'text/html'), url: (pdf.getvalue(), 'application/pdf')}), reviews)
    response = api.post('/api/v1/imports', json={'url': URL}, headers={'host': 'localhost'})
    report = api.get('/api/v1/imports/' + response.json()['id']).json()
    assert report['resources'][0]['read_state'] == 'reviewed'
    assert report['resources'][0]['gap'] is None
    assert report['resources'][0]['pages_read'] == 1
    assert report['full_read_verified'] is False


def test_body_review_claims_require_exact_text_hash(tmp_path):
    claim = {'kind': 'campus_submission', 'label': 'old claim', 'raw_text': 'old source', 'date': '2027-01-25', 'source_url': URL, 'resource_id': None, 'source_location': 'body'}
    reviews = {'schema_version': 1, 'sources': [{'source_url': URL, 'body_text_sha256': hashlib.sha256(b'OLD').hexdigest(), 'resources': [], 'date_claims': [claim]}]}
    api = client(tmp_path, FixtureFetch({URL: (b'<div id="js_content">NEW</div>', 'text/html')}), reviews)
    response = api.post('/api/v1/imports', json={'url': URL}, headers={'host': 'localhost'})
    report = api.get('/api/v1/imports/' + response.json()['id']).json()
    assert report['date_claims'] == []
    assert any(g['code'] == 'body_review_hash_changed' for g in report['gaps'])


@pytest.mark.parametrize('host', ['localhost:bad', 'localhost:8110/path', 'localhost:8110?query', 'localhost:8110#fragment'])
def test_post_rejects_malformed_host(tmp_path, host):
    assert client(tmp_path, FixtureFetch({})).post('/api/v1/imports', json={'url': URL}, headers={'host': host}).status_code == 403


def test_registration_dates_in_different_zones_are_not_auto_conflict():
    from app.importing.dates import conflicts
    from app.importing.models import DateClaim
    common = dict(kind='organizer_registration', label='registration', source_url=URL, resource_id=None, source_location='body')
    a = DateClaim(**common, raw_text='北京时间2025年1月24日04:00', date='2025-01-24')
    b = DateClaim(**common, raw_text='3:00 p.m. EST January 23, 2025', date='2025-01-23')
    assert conflicts([a, b]) == []


def test_yearless_dates_do_not_conflict_with_explicit_year_or_padding():
    from app.importing.dates import extract_dates, conflicts
    claims = extract_dates('校内提交截止2027年1月22日\n校内提交截止1月22日\n校内提交截止01月22日', URL, None, 'body')
    assert len(claims) == 3
    assert claims[1].date is None and claims[2].date is None
    assert conflicts(claims) == []


def test_journal_count_capacity_persists_across_restart(tmp_path, monkeypatch):
    from app.importing import service as module
    from app.importing.fetch import FetchError
    monkeypatch.setattr(module, 'MAX_REPORTS', 2)
    service = module.ImportService(tmp_path / 'imports', fetcher=FixtureFetch({}))
    first = service.create(URL); service.run(first.id)
    second = service.create(URL); service.run(second.id)
    with pytest.raises(FetchError) as exc:
        service.create(URL)
    assert exc.value.code == 'storage_capacity'
    restarted = module.ImportService(tmp_path / 'imports', fetcher=FixtureFetch({}))
    assert restarted.get(first.id) is not None
    with pytest.raises(FetchError):
        restarted.create(URL)
    assert len(list((tmp_path / 'imports').glob('*.json'))) == 2


def test_journal_reserves_bytes_for_active_jobs(tmp_path, monkeypatch):
    from app.importing import service as module
    from app.importing.fetch import FetchError
    monkeypatch.setattr(module, 'MAX_REPORT_BYTES', 6000)
    monkeypatch.setattr(module, 'MAX_JOURNAL_BYTES', 10000)
    service = module.ImportService(tmp_path / 'imports', fetcher=FixtureFetch({}))
    service.create(URL)
    with pytest.raises(FetchError) as exc:
        service.create(URL)
    assert exc.value.code == 'storage_capacity'


def test_oversized_worker_report_persists_terminal_failure(tmp_path, monkeypatch):
    from app.importing import service as module
    monkeypatch.setattr(module, 'MAX_REPORT_BYTES', 3000)
    service = module.ImportService(tmp_path / 'imports', fetcher=FixtureFetch({URL: (b'<div id="js_content">' + b'X'*10000 + b'</div>', 'text/html')}))
    queued = service.create(URL); service.run(queued.id)
    report = service.get(queued.id)
    assert report.status == 'failed'
    assert any(g.code == 'report_size_limit' for g in report.gaps)
    assert next((tmp_path / 'imports').glob('*.json')).stat().st_size <= 3000
    restarted = module.ImportService(tmp_path / 'imports', fetcher=FixtureFetch({}))
    assert restarted.get(queued.id).status == 'failed'


def test_startup_does_not_read_oversized_journal_files(tmp_path, monkeypatch):
    from app.importing import service as module
    root = tmp_path / 'imports'; root.mkdir()
    path = root / ('a'*32 + '.json'); path.write_bytes(b'X'*5000)
    monkeypatch.setattr(module, 'MAX_REPORT_BYTES', 3000)
    original = Path.read_text
    def checked(self, *args, **kwargs):
        assert self != path, 'Oversized report must not be read into memory'
        return original(self, *args, **kwargs)
    monkeypatch.setattr(Path, 'read_text', checked)
    service = module.ImportService(root, fetcher=FixtureFetch({}))
    assert service.get('a'*32) is None


def test_video_and_page_navigation_are_inventory_only_without_gaps(tmp_path):
    html = b'<nav><a href="https://outside.example/nav">Navigation</a></nav><div id="js_content">Notice<video src="https://outside.example/movie.mp4"></video><mp-common-video></mp-common-video></div><a href="/rules.pdf">Attachment</a>'
    from pypdf import PdfWriter
    pdf = io.BytesIO(); writer = PdfWriter(); writer.add_blank_page(width=100, height=100); writer.write(pdf)
    fixture = FixtureFetch({URL: (html, 'text/html'), 'https://www.sysu.edu.cn/rules.pdf': (pdf.getvalue(), 'application/pdf')})
    api = client(tmp_path, fixture)
    response = api.post('/api/v1/imports', json={'url': URL}, headers={'host': 'localhost'})
    report = api.get('/api/v1/imports/' + response.json()['id']).json()
    assert fixture.calls == [URL, 'https://www.sysu.edu.cn/rules.pdf']
    excluded = [r for r in report['resources'] if r['kind'] == 'video' or r['scope'] == 'page' and r['kind'] == 'link']
    assert len(excluded) >= 3
    assert all(r['read_state'] == 'discovered' and r['gap'] is None for r in excluded)
    assert all(g['resource_id'] not in {r['id'] for r in excluded} for g in report['gaps'])
    assert any('视频不在本次核读范围' in note for note in report['notes'])
    assert next(r for r in report['resources'] if r['kind'] == 'pdf')['read_state'] == 'text_extracted'


def test_outside_body_nav_does_not_mask_unsafe_body_link(tmp_path):
    html = b'<a href="https://outside.example/nav">Navigation</a><div id="js_content">Notice<a href="https://outside.example/form">Application</a></div>'
    fixture = FixtureFetch({URL: (html, 'text/html')})
    api = client(tmp_path, fixture)
    response = api.post('/api/v1/imports', json={'url': URL}, headers={'host': 'localhost'})
    report = api.get('/api/v1/imports/' + response.json()['id']).json()
    assert fixture.calls == [URL]
    assert next(r for r in report['resources'] if r['scope'] == 'body')['read_state'] == 'blocked'
    assert next(r for r in report['resources'] if r['scope'] == 'page')['gap'] is None


def test_wechat_video_iframe_is_not_fetched_but_other_iframe_is_checked(tmp_path):
    video = 'https://mp.weixin.qq.com/mp/readtemplate?t=pages/video_player_tmpl&action=mpvideo&auto=0&vid=wxv_2422822719089328129'
    ordinary = 'https://www.sysu.edu.cn/embedded-page'
    html = f'<div id="js_content">Notice<iframe src="{video}"></iframe><iframe src="{ordinary}"></iframe></div>'.encode()
    fixture = FixtureFetch({URL: (html, 'text/html'), ordinary: (b'<html>Other page</html>', 'text/html')})
    api = client(tmp_path, fixture)
    response = api.post('/api/v1/imports', json={'url': URL}, headers={'host': 'localhost'})
    report = api.get('/api/v1/imports/' + response.json()['id']).json()
    assert fixture.calls == [URL, ordinary]
    resource = next(r for r in report['resources'] if r['url'] == video)
    assert resource['kind'] == 'video' and resource['read_state'] == 'discovered'
    assert resource['gap'] is None
    assert not any(g['resource_id'] == resource['id'] for g in report['gaps'])
    assert next(r for r in report['resources'] if r['url'] == ordinary)['kind'] == 'link'


def test_yearless_numeric_ranges_require_valid_calendar_bounds():
    from app.importing.dates import extract_dates
    assert extract_dates('posted 24-48 hours after\nJanuary 23-27, 2025\n截止13月1日\n截止2月30日', URL, None, 'pdf') == []
    claims = extract_dates('校内提交截止1月22日\n活动时间2月29日', URL, None, 'body')
    assert len(claims) == 2
    assert all(claim.date is None for claim in claims)


@pytest.mark.parametrize('encoding', ['gzip', 'deflate'])
def test_bounded_fetch_decodes_compressed_html(encoding):
    import gzip
    import zlib
    from app.importing.fetch import BoundedFetcher, Budget
    html = b'<div id="js_content">Compressed public notice</div>'
    compressed = gzip.compress(html) if encoding == 'gzip' else zlib.compress(html)
    fetcher = BoundedFetcher(resolver=lambda host: ['8.8.8.8'], transport=lambda *args: (200, {'content-type': 'text/html', 'content-encoding': encoding}, compressed))
    result = fetcher.fetch(URL, Budget())
    assert result.content == html
    assert result.content_type == 'text/html'


@pytest.mark.parametrize('encoding', ['gzip', 'deflate'])
def test_compressed_bomb_is_bounded_before_inventory(tmp_path, encoding, monkeypatch):
    import gzip
    import zlib
    from app.importing import service as module
    from app.importing.fetch import BoundedFetcher, Budget, FetchError
    html = b'<div id="js_content">' + b'X'*100000 + b'</div>'
    compressed = gzip.compress(html) if encoding == 'gzip' else zlib.compress(html)
    fetcher = BoundedFetcher(resolver=lambda host: ['8.8.8.8'], transport=lambda *args: (200, {'content-type': 'text/html', 'content-encoding': encoding}, compressed))
    with pytest.raises(FetchError) as exc:
        fetcher.fetch(URL, Budget(max_file=1000))
    assert exc.value.code in ('file_limit', 'byte_limit')
    def forbidden_parse(*args):
        pytest.fail('Oversized decoded entity must never reach the inventory parser')
    monkeypatch.setattr(module, 'selected_inventory', forbidden_parse)
    class Limited:
        def fetch(self, url, budget):
            return fetcher.fetch(url, Budget(max_file=1000))
    service = module.ImportService(tmp_path / 'imports', fetcher=Limited())
    queued = service.create(URL); service.run(queued.id)
    assert service.get(queued.id).status == 'failed'
    assert service.get(queued.id).body.status == 'failed'


@pytest.mark.parametrize('encoding', ['gzip', 'deflate'])
def test_invalid_compressed_entity_has_safe_error(encoding):
    from app.importing.fetch import BoundedFetcher, Budget, FetchError
    secret = b'invalid compressed private-path sentinel'
    fetcher = BoundedFetcher(resolver=lambda host: ['8.8.8.8'], transport=lambda *args: (200, {'content-type': 'text/html', 'content-encoding': encoding}, secret))
    with pytest.raises(FetchError) as exc:
        fetcher.fetch(URL, Budget())
    assert exc.value.code == 'content_decode_failed'
    assert 'sentinel' not in str(exc.value)


def test_app_with_its_own_import_root_never_shares_the_runtime_queue_database(tmp_path):
    """A pause flag in another database must not be able to block this app's queue."""
    from app.collection.store import CollectionStore

    app = create_app(import_root=tmp_path / 'imports', import_fetcher=FixtureFetch({}),
                     import_reviews={'schema_version': 1, 'sources': []})
    database = app.state.report_coordinator.database
    assert database == tmp_path / 'collector/collection.sqlite3'
    assert not database.exists(), 'building the app must not create or touch a shared queue'
    CollectionStore(tmp_path / 'elsewhere/collection.sqlite3').set_meta('paid_paused', True)
    assert app.state.report_coordinator.store.paid_paused() is False

    challenge = client(tmp_path, _ChallengeOnly())
    response = challenge.post('/api/v1/imports', json={'url': URL}, headers={'host': 'localhost'})
    report = challenge.get('/api/v1/imports/' + response.json()['id']).json()
    assert report['body']['status'] == 'blocked'


class _ChallengeOnly:
    def fetch(self, url, budget):
        from app.importing.fetch import FetchResult
        return FetchResult('https://mp.weixin.qq.com/mp/wappoc_appmsgcaptcha', b'<div id="js_content">Notice</div>', 'text/html')
