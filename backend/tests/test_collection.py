"""Collection tests use synthetic HTML and a private temporary runtime, never the network."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.collection.config import SOURCES, Source
from app.collection.html import article_input, discover
from app.collection.store import CollectionStore
from app.collection.worker import Collector

NOW = datetime(2026, 11, 26, tzinfo=timezone.utc)
SOURCE = Source('synthetic-source','合成教务部','https://jwb.sysu.edu.cn/newscenter/notice',allow_wechat=True)
URL = f'https://{SOURCE.host}/article/42'
HTML = '<h1>测试活动</h1><span>发布日期：2026-11-26</span><div data-block-plugin-id="entity_field:node:body"><p>活动于12月在南校园举行，报名安排请以官网通知为准。这是测试公开正文。</p><a href="/a.pdf">附件</a><img src="/poster.png"></div>'


def test_discover_canonicalizes_and_rejects_untrusted_links():
    html = f'<a href="{URL}?utm_source=test#x">公告</a><a href="/article/42">重复</a><a href="https://evil.test/article/3">外站</a><a href="http://127.0.0.1/article/1">本机</a><a href="javascript:alert(1)">脚本</a>'
    assert discover('<div class="newslist">'+html+'</div>', SOURCE) == [URL]


def test_article_requires_title_and_known_body_and_tracks_unread():
    result = article_input(HTML, URL, SOURCE)
    assert result['metadata']['original_title'] == '测试活动'
    assert '活动于12月' in result['text']
    assert len(result['metadata']['unread_resources']) == 2
    assert result['metadata']['full_read_verified'] is False
    with pytest.raises(ValueError):
        article_input('<h1>标题</h1><nav>菜单不等于正文</nav>', URL, SOURCE)


def test_store_dedup_update_and_restart_do_not_repeat_paid_attempt(tmp_path):
    store = CollectionStore(tmp_path / 'collection.sqlite3')
    prepared = article_input(HTML, URL, SOURCE)
    item = store.save_document(SOURCE, URL, prepared, NOW)
    assert store.save_document(SOURCE, URL, prepared, NOW)['revision'] == 1
    job = store.reserve_attempt(NOW, daily_limit=6)
    assert job['id'] == item['id']
    reopened = CollectionStore(store.path)
    reopened.recover_interrupted(NOW)
    assert reopened.get(item['id'])['status'] == 'interrupted'
    assert reopened.reserve_attempt(NOW, daily_limit=6) is None
    changed = article_input(HTML.replace('12月', '11月'), URL, SOURCE)
    assert reopened.save_document(SOURCE, URL, changed, NOW)['revision'] == 2
    assert reopened.reserve_attempt(NOW, daily_limit=1) is None
    assert reopened.reserve_attempt(NOW + timedelta(days=1), daily_limit=1)['revision'] == 2


def test_collector_due_dedup_failure_isolation_and_queued_candidates(tmp_path):
    store = CollectionStore(tmp_path / 'collection.sqlite3')
    calls = []
    def fetch(url, source):
        calls.append(url)
        if url == source.list_url:
            return '<div class="newslist">'+''.join(f'<a href="/article/{n}">公告{n}</a>' for n in range(5))+'</div>'
        return HTML.replace('测试活动', '测试' + url.rsplit('/', 1)[-1])
    collector = Collector(store, tmp_path, sources=(SOURCE,), fetcher=fetch, article_limit=2)
    collector.tick(NOW)
    assert len(store.list_items()) == 2
    assert len(calls) == 3
    collector.tick(NOW + timedelta(minutes=1))
    assert len(calls) == 3
    collector.tick(NOW + timedelta(hours=6))
    assert len(store.list_items()) == 4
    assert len(calls) == 6
    # Existing items are revisited after unseen candidates, without duplicate records.
    collector.tick(NOW + timedelta(hours=12))
    assert len(store.list_items()) == 5


def test_budget_and_pause_are_persistent_and_failures_do_not_retry(tmp_path):
    store = CollectionStore(tmp_path / 'collection.sqlite3')
    for n in range(3):
        url = f'https://{SOURCE.host}/article/{n}'
        store.save_document(SOURCE, url, article_input(HTML, url, SOURCE), NOW)
    attempts = []
    def extract(job):
        attempts.append(job['id'])
        return {'status': 'failed', 'error_code': 'http_failed', 'pause': True}
    collector = Collector(store, tmp_path, sources=(), extractor=extract)
    collector.tick(NOW, live=True)
    assert len(attempts) == 1
    Collector(CollectionStore(store.path), tmp_path, sources=(), extractor=extract).tick(NOW, live=True)
    assert len(attempts) == 1
    assert store.list_items()[0]['status'] in {'queued', 'failed'}
    assert store.state()['paid_paused'] is True


def test_source_failures_and_empty_layout_are_visible(tmp_path):
    store = CollectionStore(tmp_path / 'collection.sqlite3')
    collector = Collector(store, tmp_path, sources=(SOURCE,), fetcher=lambda *args: '<nav> changed </nav>')
    collector.tick(NOW)
    assert store.state()['sources'][0]['error_code'] == 'listing_unavailable'
    assert store.list_items() == []


def test_feed_hides_local_paths_and_unchecked_model_fields(tmp_path):
    store = CollectionStore(tmp_path / 'collection.sqlite3')
    item = store.save_document(SOURCE, URL, article_input(HTML, URL, SOURCE), NOW)
    store.reserve_attempt(NOW, daily_limit=6)
    store.finish_attempt(item['id'], {'status': 'needs_review', 'extraction': {'title': '编造标题', 'location': '编造地点'}, 'core_passed': False, 'run_directory': 'C:/private'}, NOW)
    public = store.public_item(item['id'])
    assert public['title'] == '测试活动'
    assert public['location'] is None
    assert 'C:/private' not in str(public)
    assert public['human_review_status'] == 'pending'


def test_transport_rejects_redirects_and_unauthorized_urls():
    from app.collection.transport import validate_url
    for url in ['http://'+SOURCE.host+'/article/1', 'https://127.0.0.1/article/1', 'https://'+SOURCE.host+'@evil.test/article/1', 'https://'+SOURCE.host+'/admin', 'https://'+SOURCE.host+':8443/article/1']:
        with pytest.raises(ValueError):
            validate_url(url, SOURCE)


def test_official_outbound_wechat_uses_article_body_only():
    url = 'https://mp.weixin.qq.com/s/AbCdE_12345'
    assert discover(f'<div class="newslist"><a href="{url}">微信原文</a></div>', SOURCE) == [url]
    result = article_input('<h1>公众号标题</h1><div id="js_content"><p>公众号正文</p></div><footer>导航</footer>', url, SOURCE)
    assert '公众号正文' in result['text']
    assert '导航' not in result['text']


def test_paid_batch_waits_six_hours_even_when_watch_polls_every_minute(tmp_path):
    store = CollectionStore(tmp_path / 'collection.sqlite3')
    for n in range(5):
        url = f'https://{SOURCE.host}/article/{n}'
        store.save_document(SOURCE, url, article_input(HTML, url, SOURCE), NOW)
    attempts = []
    def extract(job):
        attempts.append(job['id'])
        return {'status': 'needs_review', 'core_passed': False}
    collector = Collector(store, tmp_path, sources=(), extractor=extract)
    collector.tick(NOW, live=True)
    collector.tick(NOW + timedelta(minutes=1), live=True)
    assert len(attempts) == 2
    collector.tick(NOW + timedelta(hours=6), live=True)
    assert len(attempts) == 4


def test_rollback_to_old_content_reuses_its_previous_result(tmp_path):
    store=CollectionStore(tmp_path/'state.sqlite3')
    a=article_input(HTML,URL,SOURCE)
    b=article_input(HTML.replace('12月','11月'),URL,SOURCE)
    item=store.save_document(SOURCE,URL,a,NOW)
    store.reserve_attempt(NOW,daily_limit=6)
    store.finish_attempt(item['id'],{'status':'interrupted','core_passed':False},NOW)
    store.save_document(SOURCE,URL,b,NOW)
    restored=store.save_document(SOURCE,URL,a,NOW)
    assert restored['status']=='interrupted'
    assert store.reserve_attempt(NOW,daily_limit=6) is None


def test_partial_snapshot_is_not_queued_and_can_be_repaired(tmp_path,monkeypatch):
    store=CollectionStore(tmp_path/'state.sqlite3')
    collector=Collector(store,tmp_path,sources=(SOURCE,),fetcher=lambda url,src: f'<div class="newslist"><a href="{URL}">通知</a></div>' if url==src.list_url else HTML)
    original=Path.write_text
    def fail_metadata(path,*args,**kwargs):
        if path.name=='source_metadata.json':raise OSError('synthetic full disk')
        return original(path,*args,**kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(Path,'write_text',fail_metadata)
        collector.tick(NOW)
    assert store.reserve_attempt(NOW,daily_limit=6) is None
    collector.tick(NOW+timedelta(hours=6))
    job=store.reserve_attempt(NOW+timedelta(hours=6),daily_limit=6)
    assert job is not None


def test_core_success_does_not_expose_failed_auxiliary_dates_or_model_notes(tmp_path):
    store=CollectionStore(tmp_path/'state.sqlite3')
    item=store.save_document(SOURCE,URL,article_input(HTML,URL,SOURCE),NOW)
    store.reserve_attempt(NOW,daily_limit=6)
    store.finish_attempt(item['id'],{'status':'needs_review','core_passed':True,'extraction':{'deadlines':[{'kind':'application_registration','raw_text':'已检查'},{'kind':'other','raw_text':'未经检查'}],'review_notes':['模型未经检查的断言']}},NOW)
    result=store.public_item(item['id'],detail=True)
    assert [d['raw_text'] for d in result['deadlines']]==['已检查']
    assert '模型未经检查的断言' not in str(result)


def test_listing_sidebar_is_not_a_notice_and_resource_secrets_are_not_public():
    assert discover(f'<aside><a href="{URL}">导航</a></aside>',SOURCE)==[]
    html=HTML.replace('/a.pdf','https://jwb.sysu.edu.cn/a.pdf?token=private').replace('/poster.png','file:///C:/private.png')
    result=article_input(html,URL,SOURCE)
    assert 'token=private' not in result['text']
    assert 'C:/private' not in result['text']
    assert 'token=private' not in str(result['metadata']['unread_resources'])


def test_reservations_use_fresh_beijing_day_across_midnight(tmp_path):
    before=datetime(2026,11,26,15,59,59,tzinfo=timezone.utc)
    after=before+timedelta(seconds=5)
    store=CollectionStore(tmp_path/'state.sqlite3')
    for n in range(2):
        url=f'https://{SOURCE.host}/article/{n}'
        store.save_document(SOURCE,url,article_input(HTML,url,SOURCE),before)
    times=iter([before,after])
    collector=Collector(store,tmp_path,sources=(),extractor=lambda job:{'status':'validated'},clock=lambda:next(times))
    collector.tick(before,live=True)
    with store.connect() as db:days=[r[0] for r in db.execute('SELECT budget_day FROM attempts ORDER BY id')]
    assert days==['2026-11-26','2026-11-27']


def test_daily_budget_never_exceeds_six_and_other_inputs_keep_running(tmp_path):
    store=CollectionStore(tmp_path/'state.sqlite3')
    for n in range(8):
        url=f'https://{SOURCE.host}/article/{n}'
        store.save_document(SOURCE,url,article_input(HTML,url,SOURCE),NOW)
    attempts=[]
    collector=Collector(store,tmp_path,sources=(),clock=lambda:NOW,extractor=lambda job:attempts.append(job['id']) or {'status':'validated'})
    for hours in [0,6,12,18]:collector.tick(NOW+timedelta(hours=hours),live=True)
    assert len(attempts)==6
    assert len(set(attempts))==6


def test_worker_excludes_a_second_instance_and_preflight_errors_are_per_article(tmp_path,monkeypatch):
    from types import SimpleNamespace
    from app.collection.worker import exclusive_worker,ExtractionRunner
    with exclusive_worker(tmp_path/'worker.lock'):
        with pytest.raises(ValueError):
            with exclusive_worker(tmp_path/'worker.lock'):pass
    monkeypatch.setattr('app.collection.worker.subprocess.run',lambda *args,**kwargs:SimpleNamespace(returncode=1,stdout='{"status":"failed","error_code":"public_input_invalid","run_directory":null}'))
    result=ExtractionRunner(tmp_path)({'id':'a'*32,'fingerprint':'b'*64})
    assert result['pause'] is False


@pytest.mark.parametrize('content_type,raw',[('text/html',b'x'*2000001),('application/pdf',b'%PDF')])
def test_transport_rejects_oversize_and_non_html(content_type,raw,monkeypatch):
    from email.message import Message
    from app.collection.transport import fetch_html,NoRedirect
    class Response:
        status=200
        headers=Message()
        headers['Content-Type']=content_type
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def read(self,n):return raw[:n]
    class Opener:
        def open(self,*args,**kwargs):return Response()
    monkeypatch.setattr('app.collection.transport.build_opener',lambda *args:Opener())
    with pytest.raises(ValueError):fetch_html(URL,SOURCE)
    with pytest.raises(ValueError):NoRedirect().redirect_request(None,None,302,'',{},'https://evil.test')


def test_newly_discovered_notices_take_priority_over_old_backlog(tmp_path):
    store=CollectionStore(tmp_path/'state.sqlite3')
    old=f'https://{SOURCE.host}/article/1'
    new=f'https://{SOURCE.host}/article/2'
    store.discover(SOURCE,[old],NOW)
    store.discover(SOURCE,[new],NOW+timedelta(hours=6))
    assert store.candidates(SOURCE,1)==[new]
