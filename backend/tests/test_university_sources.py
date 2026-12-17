from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json

import pytest

from app.collection.config import SOURCES, Source
from app.collection.html import article_input, discover, website_input
from app.collection.store import CollectionStore
from app.collection.worker import Collector
from app.importing.service import selected_inventory
from app.importing.fetch import safe_url, FetchError


NOW = datetime(2026, 12, 4, 13, tzinfo=timezone.utc)


def website(key):
    return next(s for s in SOURCES if s.id == key)


def drupal(body='<p>活动报名正文</p>'):
    return ('<div class="node--type-article"><div class="article-title"><h1>公开活动通知</h1></div>'
            '<span class="article-date">发布日期：2026-12-03</span>'
            f'<div data-block-plugin-id="entity_field:node:body" class="field-body">{body}</div></div>'
            '<footer><div class="field-body">版权与办公地址</div>发布日期：2000-01-01</footer>')


def scut(body='<p>请于12月10日前报名。</p>', date='2026-12-03'):
    return ('<nav><h1>导航标题</h1>2000-01-01</nav><h2 class="big-title">公开项目申报</h2>'
            f'<div class="metas"><span class="m2">{date}</span></div>'
            f'<div class="wp_articlecontent">{body}</div><footer>版权</footer>')


def test_two_universities_have_six_explicit_website_sources():
    ids={'public-sysu-news','public-sysu-jwb','public-sysu-xsc','public-scut-news','public-scut-student','public-scut-youth'}
    selected=[s for s in SOURCES if s.id in ids]
    assert {s.id for s in selected} == ids
    assert all(not s.wechat_only and not s.allow_wechat for s in selected)
    assert all(s.initial_backfill_days == 7 for s in selected)


def test_sysu_scoped_body_never_collects_footer_and_preserves_attachment_inventory():
    source=website('public-sysu-jwb')
    page=drupal('<h1>正文小节</h1><p>报名正文，引用发布日期：2020-01-01</p><a href="/rules.pdf">规则附件</a>')
    prepared=article_input(page,'https://jwb.sysu.edu.cn/article/42',source)
    assert prepared['metadata']['original_title']=='公开活动通知'
    assert prepared['metadata']['published_date']=='2026-12-03'
    assert '版权与办公地址' not in prepared['text']
    assert prepared['metadata']['unread_resources'][0]['url']=='https://jwb.sysu.edu.cn/rules.pdf'


def test_image_only_article_retains_gap_without_footer_body_text():
    source=website('public-sysu-xsc')
    prepared=article_input(drupal('<img src="/poster.png">'),'https://xsc.sysu.edu.cn/article/42',source)
    assert prepared['metadata']['body_text_available'] is False
    assert prepared['metadata']['content_state']=='media_only'
    assert '版权' not in prepared['text']
    assert '正文仅含图片或媒体，尚未核读' in prepared['text']
    assert len(prepared['metadata']['unread_resources'])==1


def test_scut_notice_extracts_h2_title_header_date_and_scoped_body():
    source=website('public-scut-youth')
    url='https://www2.scut.edu.cn/youth/2026/1203/c25651a641967/page.htm'
    prepared=article_input(scut('<p>引用发布日期：2020-01-01</p><h1>正文小节</h1>'),url,source)
    assert prepared['metadata']['original_title']=='公开项目申报'
    assert prepared['metadata']['published_date']=='2026-12-03'
    assert '导航标题' not in prepared['text'] and '版权' not in prepared['text']
    inventory,selector=selected_inventory(scut(),url)
    assert selector=='.wp_articlecontent' and '12月10日' in inventory['text']


@pytest.mark.parametrize('date',['','2026-02-30','2026-12-03 2026-12-04'])
def test_scut_date_is_never_guessed_from_path_or_body(date):
    source=website('public-scut-youth')
    prepared=website_input(scut('发布日期：2026-12-03',date),'',
        'https://www2.scut.edu.cn/youth/2026/1203/c25651a641967/page.htm',source)
    assert prepared['metadata']['published_date'] is None


def test_public_list_discovery_excludes_wechat_and_other_sites():
    source=website('public-scut-student')
    url='https://www2.scut.edu.cn/student/2026/1130/c9326a641654/page.htm'
    html=f'<a href="{url}">通知</a><a href="https://mp.weixin.qq.com/s/example">微信</a><a href="https://evil.test/student/2026/1130/c9326a641654/page.htm">外部</a><a href="/youth/2026/1203/c25651a641967/page.htm">其他来源</a>'
    assert discover(html,source)==[url]


def test_login_html_is_not_a_saved_notice():
    with pytest.raises(ValueError,match='authentication_required'):
        article_input('<title>统一身份认证</title><form><input type="password">账号登录</form>',
                      'https://www2.scut.edu.cn/student/2026/1202/c9326a641874/page.htm',website('public-scut-student'))


def test_scut_known_hosts_allowed_for_reports_without_broadening_to_arbitrary_hosts():
    assert safe_url('https://www2.scut.edu.cn/_upload/article/files/rules.pdf').endswith('rules.pdf')
    assert safe_url('https://news.scut.edu.cn/2026/1204/c41a61128/page.htm')
    for url in ['https://evil.scut.edu.cn/a','https://www2.scut.edu.cn.evil.test/a','https://127.0.0.1/a']:
        with pytest.raises(FetchError):safe_url(url)


def test_collector_backfills_week_persists_restart_and_does_not_generate(tmp_path):
    source=website('public-scut-youth')
    url='https://www2.scut.edu.cn/youth/2026/1203/c25651a641967/page.htm'
    calls=[]
    def fetch(target,_):
        calls.append(target)
        return f'<a href="{url}">通知</a>' if target==source.list_url else scut()
    store=CollectionStore(tmp_path/'c.sqlite3')
    Collector(store,tmp_path,sources=(source,),fetcher=fetch,article_limit=None,recent_only=True).tick(NOW)
    row,=store.list_items()
    assert json.loads(row['metadata'])['initial_follow_backfill'] is True
    assert row['status']=='needs_review' and row['processing_reason']=='historical_backfill_text_only'
    assert row['report_id'] is None
    with store.connect() as db:
        start=db.execute('SELECT start_at FROM collection_windows').fetchone()[0]
        assert datetime.fromisoformat(start).date().isoformat()=='2026-11-28'
    Collector(CollectionStore(store.path),tmp_path,sources=(source,),fetcher=fetch,article_limit=None,recent_only=True).tick(NOW+timedelta(hours=2))
    assert store.count_items()==1 and store.list_items()[0]['revision']==1
    with store.connect() as db:assert db.execute('SELECT start_at FROM collection_windows').fetchone()[0]==start


def test_wechat_links_on_public_website_remain_visible_gaps_without_fetching_them(tmp_path):
    source=website('public-sysu-jwb');calls=[]
    external='https://mp.weixin.qq.com/s/PublicNoticeLink'
    def fetch(url,_):
        calls.append(url)
        return f'<a href="/article/42">官网</a><a href="{external}">微信</a>' if url==source.list_url else drupal()
    store=CollectionStore(tmp_path/'c.sqlite3')
    collector=Collector(store,tmp_path,sources=(source,),fetcher=fetch,article_limit=None,recent_only=True)
    collector.tick(NOW);collector.tick(NOW+timedelta(hours=2))
    assert external not in calls
    state=next(s for s in store.state()['sources'] if s['id']==source.id)
    assert state['error_code']=='wechat_external_unread'
    assert state['failed_candidates']==1 and state['article_count']==1
    assert state['failed_articles'][0]['url']==external


def test_next_day_late_discovery_is_not_reclassified_as_initial_history(tmp_path):
    source=website('public-scut-youth');store=CollectionStore(tmp_path/'c.sqlite3')
    first='https://www2.scut.edu.cn/youth/2026/1203/c25651a1/page.htm'
    late='https://www2.scut.edu.cn/youth/2026/1204/c25651a2/page.htm'
    listing=[first]
    def fetch(url,_):
        if url==source.list_url:return ''.join(f'<a href="{u}">通知</a>' for u in listing)
        return scut(date='2026-12-03' if url==first else '2026-12-04')
    Collector(store,tmp_path,sources=(source,),fetcher=fetch,article_limit=None,recent_only=True).tick(NOW)
    listing.append(late)
    Collector(store,tmp_path,sources=(source,),fetcher=fetch,article_limit=None,recent_only=True).tick(NOW+timedelta(days=1))
    row=next(r for r in store.list_items() if r['url']==late)
    assert json.loads(row['metadata']).get('initial_follow_backfill') is not True
    assert row['status']=='queued' and row['processing_reason'] is None
