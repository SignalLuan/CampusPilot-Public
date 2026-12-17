from datetime import datetime,timezone,timedelta
from app.collection.config import Source
from app.collection.store import CollectionStore
from app.subscriptions.collection import RegisteredSourceCollector

NOW=datetime(2026,12,2,4,tzinfo=timezone.utc)
SOURCE=Source('wx-test','合成公众号','https://mp.weixin.qq.com/s/seed000',allow_wechat=True,list_class=None,expected_account='合成公众号',wechat_only=True)
class Subscriptions:
    def registered_sources(self):return (SOURCE,)
    def collector_sources(self):return (SOURCE,)
    def collection_start(self,source_id):return '2026-12-02T00:00:00+08:00'
def html(day='2026-12-02'):
    return f'<h1>新通知</h1><a id="js_name">合成公众号</a><span id="publish_time">{day}</span><div id="js_content"><p>学生公开活动报名通知，请按原文核对。</p></div>'
def collector(tmp_path,urls,fetch,clock=lambda:NOW,state='checked'):
    return RegisteredSourceCollector(Subscriptions(),tmp_path/'collection.sqlite3',tmp_path/'snapshots',fetcher=fetch,discovery=lambda s:{'urls':urls,'state':state},clock=clock)

def test_all_new_articles_collected_without_twenty_or_single_article_cap(tmp_path):
    urls=[f'https://mp.weixin.qq.com/s/new{i:04}' for i in range(35)]
    c=collector(tmp_path,urls,lambda u,s:html())
    assert c.run_once()
    assert CollectionStore(c.database).count_items()==35

def test_initial_day_excludes_old_and_unknown_publication_without_creating_cards(tmp_path):
    urls=['https://mp.weixin.qq.com/s/old000','https://mp.weixin.qq.com/s/unknown000','https://mp.weixin.qq.com/s/new000']
    c=collector(tmp_path,urls,lambda u,s:html('2026-12-01' if 'old' in u else '' if 'unknown' in u else '2026-12-02'))
    c.run_once()
    rows=CollectionStore(c.database).list_items()
    assert [r['url'] for r in rows]==[urls[2]]

def test_outage_uses_last_success_instead_of_only_the_last_day(tmp_path):
    from app.collection.window import CollectionWindow
    store=CollectionStore(tmp_path/'collection.sqlite3')
    windows=CollectionWindow(store)
    windows.begin(SOURCE.id,NOW,Subscriptions().collection_start(SOURCE.id))
    windows.complete(SOURCE.id,NOW)
    later=NOW+timedelta(days=4)
    lower=windows.begin(SOURCE.id,later,Subscriptions().collection_start(SOURCE.id))
    assert lower==datetime.fromisoformat(Subscriptions().collection_start(SOURCE.id))
    c=collector(tmp_path,['https://mp.weixin.qq.com/s/missed000'],lambda u,s:html('2026-12-03'),clock=lambda:later)
    c.run_once()
    assert store.count_items()==1

def test_empty_success_does_not_create_cards_and_limited_check_does_not_advance_cursor(tmp_path):
    c=collector(tmp_path,[],lambda u,s:html(),state='limited')
    c.run_once()
    assert CollectionStore(c.database).count_items()==0
    assert c.details(SOURCE.id)['discovery_state']=='limited'
    from app.collection.window import CollectionWindow
    assert CollectionWindow(CollectionStore(c.database)).last_success(SOURCE.id) is None


def test_linked_outage_article_is_drained_before_advancing_success_cursor(tmp_path):
    from app.collection.window import CollectionWindow
    store=CollectionStore(tmp_path/'collection.sqlite3');windows=CollectionWindow(store)
    windows.begin(SOURCE.id,NOW,Subscriptions().collection_start(SOURCE.id));windows.complete(SOURCE.id,NOW)
    later=NOW+timedelta(days=4)
    current='https://mp.weixin.qq.com/s/current000';missed='https://mp.weixin.qq.com/s/missed000'
    def fetch(url,source):
        return html('2026-12-06').replace('</div>',f'<a href="{missed}">文章</a></div>') if url==current else html('2026-12-03')
    c=collector(tmp_path,[current],fetch,clock=lambda:later)
    c.run_once()
    assert store.count_items()==2
    assert windows.last_success(SOURCE.id)==later


def test_base_wechat_listing_containers_do_not_drop_discovered_articles(tmp_path):
    from app.collection.config import SOURCES
    for source in (s for s in SOURCES if s.wechat_only):
        new='https://mp.weixin.qq.com/s/base-new000'
        c=collector(tmp_path/source.id,[new],lambda u,s:html().replace('合成公众号',source.expected_account))
        c.subscriptions.collector_sources=lambda:(source,)
        c.run_once()
        assert new in [r['url'] for r in CollectionStore(c.database).list_items()],source.id
