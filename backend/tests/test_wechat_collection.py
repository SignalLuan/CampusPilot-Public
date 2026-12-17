from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from app.collection.config import INTERVAL_SECONDS, SOURCES
from app.collection.html import article_input, discover
from app.collection.store import CollectionStore

NOW=datetime(2026,11,26,7,tzinfo=timezone.utc)
URL='https://mp.weixin.qq.com/s/TestWeChatPublic42'


def own_subprocess(monkeypatch,module,**overrides):
    """Replace only this module's own subprocess reference, not the shared module."""
    import subprocess as real
    import types
    proxy=types.SimpleNamespace(**{n:getattr(real,n) for n in dir(real) if not n.startswith('_')})
    for name,value in overrides.items():
        setattr(proxy,name,value)
    monkeypatch.setattr(module,'subprocess',proxy)
    return proxy


def wechat_html(account='中山大学教务部'):
    return f'<h1 id="activity-name">活动报名通知</h1><a id="js_name">{account}</a><em id="publish_time">2026年11月25日 18:30</em><div id="js_content"><p>12月1日下午三点在南校园开展活动，请有意向的同学查看报名安排。</p></div>'


def test_only_requested_wechat_accounts_are_configured_hourly():
    assert INTERVAL_SECONDS==3600
    assert {s.expected_account for s in SOURCES if s.allow_wechat}=={'中山大学教务部','中大体育','中山大学','中山大学遥感科学与技术学院','中山大学智能工程学院','中山大学电子与通信工程学院'}
    assert all(s.wechat_only for s in SOURCES[:3])
    assert all(not s.wechat_only for s in SOURCES[3:])
    assert not any('phys' in s.list_url for s in SOURCES)


def test_wechat_publisher_and_publication_date_are_from_page_not_linking_site():
    prepared=article_input(wechat_html(),URL,SOURCES[0])
    assert prepared['metadata']['publisher']=='中山大学教务部'
    assert prepared['metadata']['published_date']=='2026-11-25'
    assert prepared['metadata']['channel']=='wechat'
    with pytest.raises(ValueError,match='account_mismatch'):
        article_input(wechat_html('中山大学管理学院'),URL,SOURCES[2])
    with pytest.raises(ValueError,match='account_unverified'):
        article_input(wechat_html().replace('id="js_name"','id="unknown"'),URL,SOURCES[0])


def test_wechat_only_discovery_excludes_official_web_articles():
    html=f'<div class="newslist"><a href="/article/42">官网</a><a href="{URL}">微信</a></div>'
    assert discover(html,SOURCES[0])==[URL]


def test_six_hour_saved_schedule_is_shortened_without_resetting_budget(tmp_path):
    store=CollectionStore(tmp_path/'state.sqlite3')
    source=SOURCES[0]
    store.checked(source,NOW,21600)
    store.set_meta('next_extraction',(NOW+timedelta(hours=6)).isoformat())
    store.apply_interval(3600,NOW)
    assert store.source_due(source,NOW+timedelta(minutes=59)) is False
    assert store.source_due(source,NOW+timedelta(hours=1)) is True
    assert store.paid_due(NOW+timedelta(hours=1)) is True


def test_old_sources_are_retained_but_not_eligible_for_paid_processing(tmp_path):
    store=CollectionStore(tmp_path/'state.sqlite3')
    old=replace(SOURCES[0],id='old-web-source')
    store.save_document(old,URL,article_input(wechat_html(),URL,old),NOW)
    assert store.reserve_attempt(NOW,daily_limit=6,source_ids=tuple(s.id for s in SOURCES)) is None
    assert len(store.list_items())==1
    assert store.list_items(source_ids=tuple(s.id for s in SOURCES))==[]


def test_transport_falls_back_to_normal_browser_for_wechat_without_leaking_exceptions(monkeypatch):
    import app.collection.transport as transport
    monkeypatch.setattr(transport,'_fetch_http',lambda *args: (_ for _ in ()).throw(ValueError('redirect_blocked')))
    calls=[]
    def browser(url):
        calls.append(url)
        return wechat_html()
    monkeypatch.setattr(transport,'fetch_wechat_browser',browser)
    assert transport.fetch_html(URL,SOURCES[0])==wechat_html()
    assert calls==[URL]


def test_candidates_are_isolated_by_account_even_when_urls_are_shared(tmp_path):
    store=CollectionStore(tmp_path/'state.sqlite3')
    old=replace(SOURCES[0],id='old-source')
    store.discover(old,[URL],NOW)
    store.discover(SOURCES[0],[URL],NOW)
    assert store.candidates(SOURCES[0],2)==[URL]
    store.candidate_done(URL,NOW,'account_mismatch',source_id=old.id)
    with store.connect() as db:
        active=db.execute('SELECT error_code FROM account_candidates WHERE source_id=?',(SOURCES[0].id,)).fetchone()
    assert active[0] is None


def test_verified_active_source_adopts_old_article_without_repaying(tmp_path):
    store=CollectionStore(tmp_path/'state.sqlite3')
    old=replace(SOURCES[0],id='retired')
    prepared=article_input(wechat_html(),URL,old)
    item=store.save_document(old,URL,prepared,NOW)
    store.reserve_attempt(NOW,daily_limit=6)
    store.finish_attempt(item['id'],{'status':'interrupted'},NOW)
    migrated=store.save_document(SOURCES[0],URL,prepared,NOW)
    assert migrated['source_id']==SOURCES[0].id
    assert migrated['status']=='interrupted'
    assert store.reserve_attempt(NOW,daily_limit=6,source_ids=(SOURCES[0].id,)) is None
    changed=article_input(wechat_html().replace('活动报名通知','新活动报名通知'),URL,SOURCES[0])
    assert store.save_document(SOURCES[0],URL,changed,NOW)['source_id']==SOURCES[0].id


def test_body_quoted_publication_date_is_not_the_wechat_publication_date():
    html=wechat_html().replace('2026年11月25日 18:30','日期待定').replace('12月1日','发布日期：2025-01-01；12月1日')
    prepared=article_input(html,URL,SOURCES[0])
    assert prepared['metadata']['published_date'] is None
    header=prepared['text'].split('\n\n',1)[0]
    assert '2025-01-01' not in header


def test_stored_candidates_are_processed_when_public_discovery_is_down(tmp_path):
    from app.collection.worker import Collector
    source=SOURCES[0]
    store=CollectionStore(tmp_path/'state.sqlite3');store.discover(source,[URL],NOW)
    def fetch(url,source):
        if url==source.list_url:raise ValueError('listing_unavailable')
        return wechat_html()
    collector=Collector(store,tmp_path,sources=(source,),fetcher=fetch)
    collector.tick(NOW)
    assert len(store.list_items())==1
    assert store.state()['sources'][0]['error_code']=='listing_unavailable'


def test_browser_timeout_closes_owned_process_tree_and_uses_separate_profiles(tmp_path,monkeypatch):
    import subprocess
    import app.collection.browser as browser
    killed=[];commands=[]
    class Process:
        pid=12345
        returncode=None
        def communicate(self,timeout=None):raise subprocess.TimeoutExpired('node',timeout)
        def poll(self):return self.returncode
    proc=Process()
    monkeypatch.setattr(browser,'ROOT',tmp_path)
    monkeypatch.setattr(browser,'chrome_executable',lambda:'test-owned-chrome')
    own_subprocess(monkeypatch,browser,Popen=lambda command,**kwargs:commands.append(command) or proc)
    def terminate(process):killed.append(process.pid);process.returncode=1
    monkeypatch.setattr(browser,'terminate_owned_tree',terminate)
    for _ in range(2):
        with pytest.raises(ValueError,match='browser_unavailable'):browser.fetch_wechat_browser(URL)
    assert killed==[12345,12345]
    assert commands[0][commands[0].index('--profile')+1]!=commands[1][commands[1].index('--profile')+1]
