from dataclasses import replace
from datetime import datetime, timezone
import json

import pytest

from app.collection.config import SOURCES
from app.collection.html import article_input
from app.collection.store import CollectionStore
from app.collection.worker import Collector


SGES, ISE, SECE = SOURCES[3:6]
NOW = datetime(2026, 12, 3, 8, tzinfo=timezone.utc)


def drupal(body, published='2026-12-03'):
    return ('<nav>菜单内容</nav><div class="article-title"><h1>官网文章标题</h1>'
            f'<span class="article-date">发布日期：{published}</span></div>'
            f'<div data-block-plugin-id="entity_field:node:body">{body}</div>'
            '<aside>发布日期：2020-01-01</aside>')


def collect(tmp_path, source, listing, page, *, start='2026-12-02T00:00:00+08:00'):
    store = CollectionStore(tmp_path / 'collection.sqlite3')
    Collector(store, tmp_path, sources=(source,), article_limit=None, recent_only=True,
              start_at=datetime.fromisoformat(start),
              fetcher=lambda url, _: listing if url == source.list_url else page).tick(NOW)
    with store.connect() as db:
        state = dict(db.execute('SELECT * FROM sources WHERE id=?', (source.id,)).fetchone())
        window = dict(db.execute('SELECT * FROM collection_windows WHERE source_id=?', (source.id,)).fetchone())
    return store, state, window


def test_drupal_article_header_wins_over_body_headings_and_unrelated_dates():
    prepared = article_input(drupal('<h1>正文小节</h1><p>实际正文</p>'),
                             'https://sges.sysu.edu.cn/article/1721', SGES)
    assert prepared['metadata']['original_title'] == '官网文章标题'
    assert prepared['metadata']['published_date'] == '2026-12-03'
    assert '原始标题：官网文章标题' in prepared['text']
    assert '正文小节' in prepared['text'] and '菜单内容' not in prepared['text']


def test_old_empty_article_does_not_block_current_window(tmp_path):
    store, state, window = collect(tmp_path, ISE, '<a href="/article/1784">旧文章</a>',
                                   drupal('', '2026-10-29'))
    assert store.count_items() == 0
    assert state['error_code'] is None
    assert window['successful_through'] is not None
    with store.connect() as db:
        assert db.execute('SELECT error_code FROM account_candidates').fetchone()[0] == 'outside_collection_window'


def test_recent_empty_article_is_still_a_read_failure(tmp_path):
    store, state, window = collect(tmp_path, ISE, '<a href="/article/1784">新文章</a>', drupal(''))
    assert store.count_items() == 0
    assert state['error_code'] == 'article_unavailable'
    assert window['successful_through'] is None


def electronics(body='公开通知正文'):
    return f'<h1>官网通知</h1><div class="cont"><p>{body}</p></div>'


def test_listing_date_collects_recent_article_and_preserves_evidence(tmp_path):
    listing = '<ul><li><span class="time">2026-12-03</span><a href="news/123.htm">官网通知</a></li></ul>'
    store, state, window = collect(tmp_path, SECE, listing, electronics('截止日期：2027-01-31'))
    assert state['error_code'] is None
    assert window['successful_through'] is not None
    row, = store.list_items()
    metadata = json.loads(row['metadata'])
    assert metadata['published_date'] == '2026-12-03'
    evidence = metadata['publication_evidence']
    assert evidence['source_url'] == SECE.list_url
    assert evidence['article_url'] == row['url']
    assert evidence['date_text'] == '2026-12-03'
    assert len(evidence['listing_sha256']) == 64
    assert '发布日期：2026-12-03' in row['source_text']


def test_listing_date_excludes_old_article_even_with_empty_body(tmp_path):
    listing = '<li><span class="time">2025-07-21</span><a href="news/123.htm">旧通知</a></li>'
    store, state, window = collect(tmp_path, SECE, listing, '<h1>旧通知</h1>')
    assert store.count_items() == 0
    assert state['error_code'] is None
    assert window['successful_through'] is not None


@pytest.mark.parametrize('listing', [
    '<span class="time">2026-12-03</span><li><a href="news/123.htm">没有日期</a></li>',
    '<li><span class="time">2026-12-03</span><a href="news/456.htm">另一文章</a></li><li><a href="news/123.htm">没有日期</a></li>',
    '<li><span class="time">2026-02-30</span><a href="news/123.htm">无效日期</a></li>',
    '<li><span class="time">2026-12-03</span><span class="time">2026-12-02</span><a href="news/123.htm">冲突</a></li>',
    '<li><span class="time">2026-12-03</span><a href="news/123.htm">同一文章</a></li><li><span class="time">2026-12-02</span><a href="news/123.htm">日期冲突</a></li>',
])
def test_listing_dates_never_leak_across_articles_or_guess_invalid_dates(tmp_path, listing):
    # Explicit seed ensures the target is still inspected when only another link has a date.
    source = replace(SECE, seed_urls=('https://sece.sysu.edu.cn/news/123.htm',))
    store, state, window = collect(tmp_path, source, listing, electronics())
    assert state['error_code'] == 'publication_date_unknown'
    assert window['successful_through'] is None
    assert not any(row['url'].endswith('/123.htm') for row in store.list_items())


def test_listing_date_is_authoritative_over_dates_quoted_in_body(tmp_path):
    listing = '<li><span class="time">2026-12-03</span><a href="news/123.htm">通知</a></li>'
    store, state, _ = collect(tmp_path, SECE, listing,
                              electronics('引用旧通知：发布时间：2020-01-01'))
    row, = store.list_items()
    metadata = json.loads(row['metadata'])
    assert metadata['published_date'] == '2026-12-03'
    assert metadata['publication_evidence']['date_text'] == '2026-12-03'


def test_body_date_cannot_replace_missing_listing_evidence(tmp_path):
    listing = '<li><a href="news/123.htm">通知</a></li>'
    store, state, window = collect(tmp_path, SECE, listing,
                                  electronics('引用旧通知：发布时间：2020-01-01'))
    assert store.count_items() == 0
    assert state['error_code'] == 'publication_date_unknown'
    assert window['successful_through'] is None
