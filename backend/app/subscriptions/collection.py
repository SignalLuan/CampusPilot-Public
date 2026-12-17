"""Collect approved public sources once for everyone, without model calls."""
from html import escape
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from app.collection.worker import Collector, exclusive_worker
from app.collection.store import CollectionStore
from app.collection.window import CollectionWindow
from app.collection.transport import fetch_html
from app.collection.html import article_input, discover
from .discovery import PublicWechatDiscovery
from app.collection.config import SOURCES


class RegisteredSourceCollector:
    def __init__(self,subscriptions,database,root,*,fetcher=fetch_html,discovery=None,clock=None,original_root=None):
        self.subscriptions=subscriptions;self.database=Path(database);self.root=Path(root)
        self.original_root=Path(original_root) if original_root is not None else self.root
        self.fetcher=fetcher;self.stopped=threading.Event();self.thread=None
        self.discovery=discovery if discovery is not None else PublicWechatDiscovery()
        self.clock=clock or (lambda:datetime.now(timezone.utc))

    def run_once(self):
        sources=tuple(s for s in self.subscriptions.collector_sources() if s.wechat_only and self.subscriptions.collection_start(s.id) is not None)
        if not sources:return False
        try:
            with exclusive_worker(self.database.with_suffix('.registered.lock')):
                store=CollectionStore(self.database)
                now=self.clock()
                windows=CollectionWindow(store)
                source=next((s for s in sources if store.source_due(s,now) or windows.expands(s.id,self.subscriptions.collection_start(s.id))),None)
                if source is None:return False
                # The generic worker also checks due times. Expedite only a new
                # earlier request; begin() persists it before any article reads.
                if not store.source_due(source,now):
                    with store.connect() as db:db.execute('UPDATE sources SET next_check=? WHERE id=?',(now.isoformat(),source.id))
                result=self.discovery(source)
                listing=True
                def fetch(url,selected):
                    nonlocal listing
                    # These sources start from explicit approved articles, not an invented account feed.
                    if listing:
                        listing=False
                        from app.collection.html import canonical_article
                        candidates=list(selected.seed_urls)
                        for candidate in result['urls']:
                            try:candidates.append(canonical_article(candidate,selected))
                            except (ValueError,TypeError):continue
                        links=''.join('<a href="'+escape(seed,quote=True)+'">公开文章</a>' for seed in dict.fromkeys(candidates))
                        return '<div class="'+escape(selected.list_class or '',quote=True)+'">'+links+'</div>'
                    return self.fetcher(url,selected)
                followed_at=getattr(self.subscriptions,'collection_followed_at',lambda source_id:None)(source.id)
                Collector(store,root=self.original_root if source.id in {s.id for s in SOURCES} else self.root,sources=(source,),fetcher=fetch,article_limit=None,recent_only=True,start_at=self.subscriptions.collection_start(source.id),discovery_complete=result['state']=='checked',historical_before=followed_at).tick(now,live=False,record_global_state=False)
                with store.connect() as db:
                    db.execute("UPDATE notices SET processing_reason='source_text_only' WHERE source_id=? AND report_id IS NULL AND status='queued'",(source.id,))
                with store.connect() as db:
                    db.execute('CREATE TABLE IF NOT EXISTS source_monitoring(source_id TEXT PRIMARY KEY,discovery_state TEXT NOT NULL)')
                    db.execute('INSERT OR REPLACE INTO source_monitoring VALUES(?,?)',(source.id,'limited' if result['state']=='limited' else 'checked'))
                return True
        except ValueError as exc:
            if str(exc)=='worker_already_running':return False
            raise

    def status(self,source_id):
        if not self.database.exists():return 'queued'
        store=CollectionStore(self.database,readonly=True)
        with store.connect() as db:
            row=db.execute('SELECT error_code FROM sources WHERE id=?',(source_id,)).fetchone()
            if db.execute('SELECT 1 FROM notices WHERE source_id=? LIMIT 1',(source_id,)).fetchone():return 'collected'
            if row and row['error_code']:return 'failed'
        return 'queued'

    def details(self,source_id):
        requested=self.subscriptions.collection_start(source_id)
        result={'mode':'public_links','last_checked_at':None,'next_check_at':None,'discovery_state':'waiting',
                'window_start_at':requested,'backfill_state':'waiting','last_successful_at':None,
                'message':'新关注会尝试补查此前一个月内可发现的公开文章，之后定期检查；公开渠道可能漏推。','article_count':0}
        if not self.database.exists():return result
        store=CollectionStore(self.database,readonly=True)
        with store.connect() as db:
            row=db.execute('SELECT last_checked,next_check,error_code FROM sources WHERE id=?',(source_id,)).fetchone()
            try:window=db.execute('SELECT covered_start,successful_through FROM collection_windows WHERE source_id=?',(source_id,)).fetchone()
            except sqlite3.OperationalError:window=None
            pending=not window or not window['covered_start'] or (requested is not None and datetime.fromisoformat(requested)<datetime.fromisoformat(window['covered_start']))
            if window:result['last_successful_at']=window['successful_through']
            result['article_count']=db.execute('SELECT count(*) FROM notices WHERE source_id=?',(source_id,)).fetchone()[0]
            if row:
                result.update(last_checked_at=row['last_checked'],next_check_at=row['next_check'],discovery_state='checked')
                try:search=db.execute('SELECT discovery_state FROM source_monitoring WHERE source_id=?',(source_id,)).fetchone()
                except sqlite3.OperationalError:search=None
                if search:result['discovery_state']=search[0]
                result['backfill_state']='waiting' if pending else 'checked'
                result['message']='已检查当前窗口内可发现的公开文章，后续定期检查并补查中断；公开渠道可能漏推。'
                if pending:result['message']='首次历史补查尚未完成，后台会继续重试；公开渠道可能漏推。'
                if result['discovery_state']=='limited':
                    if pending:result['backfill_state']='limited'
                    result['message']='公开检索要求验证或暂不可用，本次未确认全部新文章；会按时重试。'
                if row['error_code']:
                    if pending:result['backfill_state']='retrying'
                    if result['article_count']:
                        result['message']=f"已保存 {result['article_count']} 篇文章；另有部分文章暂未读到，后台会按时重试。微信验证不会影响已经保存的文章。"
                    else:
                        result['message']='本次未读到文章，可能需要微信验证或稍后重试；请提供可正常打开的原始文章分享链接。'
        return result

    def _run(self):
        while not self.stopped.is_set():
            try:self.run_once()
            except (OSError,ValueError,sqlite3.Error):pass
            self.stopped.wait(2)

    def start(self):
        if self.thread and self.thread.is_alive():return
        self.stopped.clear();self.thread=threading.Thread(target=self._run,name='registered-source-collector',daemon=True);self.thread.start()

    def stop(self):
        self.stopped.set()
        if self.thread:self.thread.join(timeout=90)
