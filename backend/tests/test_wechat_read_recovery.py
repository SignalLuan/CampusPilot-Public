from datetime import datetime, timedelta, timezone
from app.collection.config import Source
from app.collection.store import CollectionStore
from app.collection.window import CollectionWindow
from app.collection.worker import Collector
from app.subscriptions.collection import RegisteredSourceCollector

NOW = datetime(2026,12,3,16,tzinfo=timezone.utc)
SOURCE = Source('wx-late', '测试公众号', 'https://mp.weixin.qq.com/s/seed123', allow_wechat=True, expected_account='测试公众号', wechat_only=True)

def test_late_discovered_article_inside_follow_window_is_retained(tmp_path):
    store=CollectionStore(tmp_path/'collection.sqlite3')
    window=CollectionWindow(store)
    window.begin(SOURCE.id,NOW-timedelta(days=1),'2026-11-03T00:00:00+08:00')
    window.complete(SOURCE.id,NOW-timedelta(days=1))
    url='https://mp.weixin.qq.com/s/late123'
    html='<h1>较晚发现的文章</h1><a id="js_name">测试公众号</a><em id="publish_time">2026年11月28日</em><div id="js_content">这是当时未被公开检索发现的活动正文。</div>'
    def fetch(value,source):
        return f'<div class="newslist"><a href="{url}">文章</a></div>' if value==SOURCE.list_url else html
    Collector(store,tmp_path,sources=(SOURCE,),fetcher=fetch,recent_only=True,start_at='2026-11-03T00:00:00+08:00',historical_before='2026-12-03T00:00:00+08:00').tick(NOW)
    assert store.count_items()==1
    assert store.list_items()[0]['processing_reason']=='historical_backfill_text_only'

def test_date_skips_are_not_failed_reads_and_sources_have_separate_counts(tmp_path):
    store=CollectionStore(tmp_path/'collection.sqlite3')
    store.checked(SOURCE,NOW,3600)
    for suffix,code in [('old','outside_collection_window'),('captcha','wechat_verification_required'),('mismatch','account_mismatch')]:
        url='https://mp.weixin.qq.com/s/'+suffix+'123'
        store.discover(SOURCE,[url],NOW)
        store.candidate_done(url,NOW,code,source_id=SOURCE.id)
    state=store.state(source_ids=(SOURCE.id,))
    assert state['failed_candidates']==1
    assert state['skipped_candidates']==1
    assert state['sources'][0]['failed_candidates']==1
    assert state['sources'][0]['skipped_candidates']==1

def test_partial_source_keeps_success_visible_and_explains_failures(tmp_path):
    class Subscriptions:
        def collection_start(self,source_id):return '2026-11-03T00:00:00+08:00'
    collector=RegisteredSourceCollector(Subscriptions(),tmp_path/'collection.sqlite3',tmp_path)
    store=CollectionStore(collector.database)
    from app.collection.html import article_input
    html='<h1>已读文章</h1><a id="js_name">测试公众号</a><em id="publish_time">2026年12月1日</em><div id="js_content">已经保存的真实正文。</div>'
    store.save_document(SOURCE,'https://mp.weixin.qq.com/s/good123',article_input(html,'https://mp.weixin.qq.com/s/good123',SOURCE),NOW)
    store.checked(SOURCE,NOW,3600,'wechat_verification_required')
    assert collector.status(SOURCE.id)=='collected'
    assert '已保存 1 篇' in collector.details(SOURCE.id)['message']

def test_upgrade_reopens_old_window_exclusions_once_without_resetting_other_errors(tmp_path):
    store=CollectionStore(tmp_path/'collection.sqlite3')
    with store.connect() as db:
        db.execute('CREATE TABLE collection_windows(source_id TEXT PRIMARY KEY,start_at TEXT NOT NULL,successful_through TEXT,covered_start TEXT)')
        db.execute('INSERT INTO collection_windows VALUES(?,?,?,?)',(SOURCE.id,'2026-11-03T00:00:00+08:00',NOW.isoformat(),'2026-11-03T00:00:00+08:00'))
    old='https://mp.weixin.qq.com/s/old123'
    blocked='https://mp.weixin.qq.com/s/block123'
    store.discover(SOURCE,[old,blocked],NOW)
    store.candidate_done(old,NOW,'outside_collection_window',source_id=SOURCE.id)
    store.candidate_done(blocked,NOW,'wechat_verification_required',source_id=SOURCE.id)
    windows=CollectionWindow(store)
    windows.begin(SOURCE.id,NOW,'2026-11-03T00:00:00+08:00')
    assert old in store.candidates(SOURCE,-1)
    with store.connect() as db:
        assert db.execute('SELECT error_code FROM account_candidates WHERE url=?',(blocked,)).fetchone()[0]=='wechat_verification_required'
    store.candidate_done(old,NOW,'outside_collection_window',source_id=SOURCE.id)
    windows.begin(SOURCE.id,NOW+timedelta(hours=1),'2026-11-03T00:00:00+08:00')
    assert old not in store.candidates(SOURCE,-1)
