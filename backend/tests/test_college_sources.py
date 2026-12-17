from dataclasses import replace
import pytest

from app.collection.config import SOURCES, Source
from app.collection.html import article_input, discover, canonical_article
from app.collection.store import CollectionStore
from app.collection.worker import Collector
from test_collection import NOW, HTML
from test_wechat_collection import wechat_html
from app.importing.service import selected_inventory


def test_college_website_paths_are_host_and_article_scoped():
    remote,intelligent,electronics=SOURCES[3:6]
    assert discover('<a href="/article/1760">公告</a><a href="/node/25">学院概况</a>',remote)==['https://sges.sysu.edu.cn/article/1760']
    assert canonical_article('/zs/zs01/1422261.htm',electronics)=='https://sece.sysu.edu.cn/zs/zs01/1422261.htm'
    for url in ['/about/index.htm','/student/student03/index.htm','https://evil.test/zs/zs01/1422261.htm','https://sece.sysu.edu.cn:444/zs/zs01/1422261.htm']:
        with pytest.raises(ValueError):canonical_article(url,electronics)
    with pytest.raises(ValueError,match='account_mismatch'):
        article_input(wechat_html('其他学院'),'https://mp.weixin.qq.com/s/CollegeAccountTest',intelligent)


def test_electronics_html_has_a_dedicated_body_and_title():
    source=SOURCES[5]
    html='<html><head><title>学院</title></head><body><nav>不要提取导航</nav><h1>合成招生通知</h1><p>发布时间：2026-11-22</p><div class="cont"><p>欢迎报名研究生项目。</p></div></body></html>'
    prepared=article_input(html,'https://sece.sysu.edu.cn/zs/zs01/1422261.htm',source)
    assert prepared['metadata']['original_title']=='合成招生通知'
    assert prepared['metadata']['published_date']=='2026-11-22'
    assert prepared['metadata']['channel']=='official_website'
    assert '欢迎报名' in prepared['text'] and '不要提取导航' not in prepared['text']
    inventory,selector=selected_inventory(html,'https://sece.sysu.edu.cn/zs/zs01/1422261.htm')
    assert selector=='.cont' and '欢迎报名' in inventory['text']
    assert selected_inventory(html,'https://other.sysu.edu.cn/article/123')[1] is None


def test_six_due_sources_each_receive_budget_before_any_gets_second_slot(tmp_path):
    sources=tuple(Source(str(i),'合成学院',f'https://x{i}.sysu.edu.cn/',list_class=None) for i in range(6))
    def fetch(url,source):
        if url==source.list_url:return '<a href="/article/1">1</a><a href="/article/2">2</a>'
        return HTML
    store=CollectionStore(tmp_path/'c.sqlite3')
    Collector(store,tmp_path,sources=sources,fetcher=fetch,article_limit=6).tick(NOW)
    assert {r['source_id'] for r in store.list_items()}=={s.id for s in sources}
