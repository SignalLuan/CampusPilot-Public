"""One API-owned, version-bound FIFO for both report entry points."""
import hashlib
import json
import queue
import threading
from pathlib import Path
from app.collection.config import SOURCES
from app.collection.store import CollectionStore
from app.collection.worker import exclusive_worker
from app.importing.browser import BrowserCapture
from app.importing.fetch import FetchError
from app.importing.activity import activity_state


def creation_order(report):
    """Persisted sequence decides recovery order; journals saved without one predate every sequenced report."""
    return (report.created_seq is not None, report.created_seq or 0, report.created_at, report.id)


class RetryError(Exception):
    """A refusal that is safe to show: a fixed code, never a stored value."""

    def __init__(self,code):
        self.code=code
        super().__init__(code)


class ReportCoordinator:
    def __init__(self,imports,store,root,*,database=None,sources_provider=None,snapshot_root_provider=None,automatic_source_ids_provider=None,model_budget=None):
        self.imports,self._store,self.root=imports,store,Path(root)
        self.database=database or self.root/'runtime_data/collector/collection.sqlite3'
        self.sources_provider=sources_provider;self.snapshot_root_provider=snapshot_root_provider
        self.automatic_source_ids_provider=automatic_source_ids_provider;self.model_budget=model_budget
        self.automatic_notice_filter=None
        self.automatic_report_filter=None
        self.jobs=queue.Queue();self.pending=set();self.lock=threading.RLock()
        self.started=False;self.current=None;self.stop_event=threading.Event();self.thread=None
        self.owner=None;self.problem=None
        # Journals whose version link is still being written. scan() must not treat them
        # as orphans while a retry owns them.
        self._linking=set()
        # Test seam only: called with the new report id after its journal exists and
        # before the version link is written, so a regression can force the interleaving.
        self.before_link=None
        # Test seam only: called after the link exists and before the queue entry, which is
        # the second window a concurrent scan() could previously mistake for an orphan.
        self.after_link=None

    @property
    def store(self):
        if self._store is None:self._store=CollectionStore(self.database)
        return self._store

    def source_ids(self):return tuple(s.id for s in (self.sources_provider() if self.sources_provider else SOURCES))

    def automatic_report_allowed(self,row):
        if json.loads(row.get('metadata') or '{}').get('initial_follow_backfill') is True:return False
        return self.automatic_report_filter is None or self.automatic_report_filter(row)

    @staticmethod
    def processed_legacy_notice(row):
        return row.get('status')=='validated' or bool(row.get('core_passed')) or bool(row.get('extraction'))

    def budget_wait(self):return self.model_budget is not None and not self.model_budget.available()

    def enqueue(self,report_id,notice_id=None,fingerprint=None):
        with self.lock:
            if report_id in self.pending:return
            report=self.imports.get(report_id)
            if not report or report.status!='queued':return
            self.pending.add(report_id);self.jobs.put((report_id,notice_id,fingerprint))

    def submit_manual(self,report_id):
        self.enqueue(report_id)
        if not self.started:self.drain_once()

    def submit_notice(self,notice_id):
        with self.lock:
            row=self.store.get(notice_id)
            if not row or row['source_id'] not in self.source_ids():raise FetchError('invalid_notice','未找到当前账号公告')
            if row.get('report_id'):
                report=self.imports.get(row['report_id'])
                if report:
                    self.enqueue(report.id,notice_id,row['fingerprint']);return report
                self.store.report_state(notice_id,'failed','关联报告暂不可用；原文仍保留',fingerprint=row['fingerprint'])
                raise FetchError('report_missing','关联报告暂不可用')
            report=self.imports.create(row['url'],queued=True,origin='automatic',version_fingerprint=row['fingerprint'])
            linked=self.store.attach_report(notice_id,report.id,row['fingerprint'])
            if linked!=report.id:return self.imports.get(linked)
            self.enqueue(report.id,notice_id,row['fingerprint']);return report

    def generation_ready(self):
        """Credential presence only; it never proves the model would answer."""
        return bool(getattr(self.imports.activity_generator,'configured',True))

    def retry_notice(self,item_id,expected_report_id,expected_fingerprint):
        """Rebuild one failed automatic report for the exact version the caller observed."""
        row=self.store.get(item_id)
        if not row or row['source_id'] not in self.source_ids():raise RetryError('not_found')
        if row['fingerprint']!=expected_fingerprint:raise RetryError('version_changed')
        if row['report_id']!=expected_report_id:raise RetryError('link_changed')
        report=self.imports.get(expected_report_id)
        if not report or report.source_url!=row['url']:raise RetryError('link_changed')
        # A missing activity report still leaves the journal finished, so the notice state
        # (failed/interrupted) decides retryability and a ready activity always blocks it.
        if row['status'] not in ('failed','interrupted'):raise RetryError('not_retryable')
        if report.status in ('queued','running'):raise RetryError('busy')
        if report.activity and report.activity.status=='ready':raise RetryError('not_retryable')
        if self.store.paid_paused():raise RetryError('paused')
        if not self.generation_ready():raise RetryError('generation_unavailable')
        with self.lock:
            if self.current==expected_report_id or expected_report_id in self.pending:raise RetryError('busy')
            # Journal, registration, version link and queue entry all land inside one
            # critical section, and scan() takes the same lock before it reads a link and
            # decides. It can then never observe the journal without its link, and it can
            # never act on a link it read before this section started.
            try:
                created=self.imports.create(row['url'],queued=True,origin='automatic',version_fingerprint=expected_fingerprint)
            except FetchError as error:
                raise RetryError('storage_capacity' if error.code=='storage_capacity' else 'busy')
            self._linking.add(created.id)
            try:
                if self.before_link:self.before_link(created.id)
                with self.imports.lock:
                    fresh=self.imports.get(created.id)
                    fresh.notes.append(f'按明确重试从原报告 {expected_report_id} 重建；原报告、原文快照与其他版本均保留。')
                    fresh.notes.append('重试不修改原报告的失败记录，也不代表旧报告的内容已经核读。')
                    self.imports._save(fresh)
                linked=self.store.rebind_report(item_id,expected_report_id,expected_fingerprint,created.id)
                if linked!=created.id:
                    with self.imports.lock:
                        current=self.imports.get(created.id)
                        if current and current.status=='queued':
                            current.status='interrupted'
                            current.activity=activity_state('failed','重试未能关联到预期版本；未调用模型，未自动重试。')
                            current.notes.append('重试期间公告关联或版本发生变化，这份新建报告不会执行。')
                            self.imports._save(current)
                    raise RetryError(linked if linked in ('not_found','version_changed','link_changed','not_retryable') else 'link_changed')
                if self.after_link:self.after_link(created.id)
                self.enqueue(created.id,item_id,expected_fingerprint)
            finally:
                self._linking.discard(created.id)
        if not self.started:self.drain_once()
        return self.imports.get(created.id)

    def _capture(self,notice_id,fingerprint):
        row=self.store.get(notice_id)
        if not row:raise ValueError('notice_missing')
        snapshot_root=Path(self.snapshot_root_provider(row)) if self.snapshot_root_provider else self.root
        directory=snapshot_root/'data/samples'/('AUTO_'+notice_id+'_'+fingerprint[:16])
        for path in (directory,*directory.parents):
            if path.is_symlink() or path.is_junction():raise ValueError('snapshot_unavailable')
        raw=(directory/'source.html').read_bytes()
        metadata=json.loads((directory/'source_metadata.json').read_text(encoding='utf-8'))
        text=(directory/'source.txt').read_bytes()
        if len(raw)>2_000_000 or hashlib.sha256(raw).hexdigest()!=metadata['raw_sha256'] or hashlib.sha256(text).hexdigest()!=fingerprint:raise ValueError('snapshot_unavailable')
        return BrowserCapture(row['url'],raw,'text/html; charset=utf-8',title=metadata.get('original_title') or '',author=metadata.get('publisher') or '',published_at=metadata.get('published_date') or '')

    def _finalize(self,report,notice_id,fingerprint):
        ready=report.activity and report.activity.status=='ready'
        reason=None if ready else ('；'.join(report.activity.warnings) if report.activity else '报告未完成；原文仍保留')
        status='validated' if ready else 'interrupted' if report.status=='interrupted' else 'failed'
        self.store.report_state(notice_id,status,reason,fingerprint=fingerprint)
        if reason and any(word in reason for word in ('限流','凭据','额度不足','网络请求失败或超时')):
            self._pause(report.id,reason)

    def _pause(self,report_id,reason):
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute("SELECT value FROM meta WHERE key='handled_report_pauses'").fetchone()
            try:handled=json.loads(row[0]) if row else []
            except (TypeError,ValueError):handled=[]
            if not isinstance(handled,list):handled=[]
            if report_id in handled:return
            handled.append(report_id)
            db.executemany('INSERT OR REPLACE INTO meta VALUES (?,?)',[('handled_report_pauses',json.dumps(handled)),('paid_paused','true'),('report_pause_reason',json.dumps(reason))])

    def drain_once(self):
        if self.model_budget:
            from app.model_budget import BudgetRefused
            try:
                with self.model_budget.work_slot():return self._drain_once()
            except BudgetRefused:return False
        return self._drain_once()

    def _drain_once(self):
        # Unlinked historical placeholders are not real active jobs. Retire them
        # before paid gates so publication-based retention can safely handle them.
        if self.automatic_notice_filter is not None:
            held_reason='仅保留原文，等待符合关注时间窗口'
            with self.store.connect() as db:
                held=[dict(row) for row in db.execute("SELECT * FROM notices WHERE status='interrupted' AND report_id IS NULL AND processing_reason=?",(held_reason,))]
            for row in held:
                if row['source_id'] in self.source_ids() and self.automatic_notice_filter(row):
                    historical=not self.automatic_report_allowed(row)
                    if historical and self.processed_legacy_notice(row):continue
                    self.store.report_state(row['id'],'needs_review' if historical else 'queued',
                                            'historical_backfill_text_only' if historical else None,fingerprint=row['fingerprint'])
            for row in self.store.pending_reports(self.source_ids()):
                if self.processed_legacy_notice(row) and not self.automatic_report_allowed(row):continue
                if not self.automatic_notice_filter(row):
                    self.store.report_state(row['id'],'interrupted',held_reason,fingerprint=row['fingerprint'])
                elif not self.automatic_report_allowed(row):
                    self.store.report_state(row['id'],'needs_review','historical_backfill_text_only',fingerprint=row['fingerprint'])
        if self.store.paid_paused():return False
        if self.budget_wait():return False
        try:report_id,notice_id,fingerprint=self.jobs.get_nowait()
        except queue.Empty:return False
        self.current=report_id
        try:
            if notice_id:self.store.report_state(notice_id,'extracting','正在读取图片/附件并生成完整报告',fingerprint=fingerprint)
            capture=self._capture(notice_id,fingerprint) if notice_id else None
            self.imports.run(report_id,initial_capture=capture)
            report=self.imports.get(report_id)
            if notice_id and report:self._finalize(report,notice_id,fingerprint)
            elif report and report.activity and report.activity.status!='ready':
                reason='；'.join(report.activity.warnings)
                if any(word in reason for word in ('限流','凭据','额度不足','网络请求失败或超时')):
                    self._pause(report_id,reason)
        except Exception:
            self.problem='报告存储或读取暂不可用；本次已停止，原文保留，未自动重复付费。'
            report=self.imports.get(report_id)
            if report:
                report.status='failed';report.activity=activity_state('failed',self.problem)
                try:
                    with self.imports.lock:self.imports._save(report)
                except Exception:
                    with self.imports.lock:self.imports.reports[report_id]=report
            try:
                if notice_id:self.store.report_state(notice_id,'failed',self.problem,fingerprint=fingerprint)
            except Exception:pass
        finally:
            self.current=None
            with self.lock:self.pending.discard(report_id)
            self.imports.active.discard(report_id);self.jobs.task_done()
        return True

    def _recover_automatic(self,report):
        """An automatic report saved before its version link must never run as a manual job."""
        with self.lock:
            if report.id in self._linking:
                # A retry owns this journal and is writing its link right now; stealing it
                # here would turn the retry into a permanently interrupted report.
                return False
        for row in self.store.pending_reports(self.source_ids()):
            if row['url']!=report.source_url:continue
            # The URL alone is not proof; only the version recorded at creation may be rebound.
            if report.version_fingerprint and report.version_fingerprint==row['fingerprint']:
                if self.store.attach_report(row['id'],report.id,row['fingerprint'])==report.id:
                    self.enqueue(report.id,row['id'],row['fingerprint']);return True
            break
        with self.imports.lock:
            current=self.imports.get(report.id)
            if not current or current.status!='queued':return False
            reason='未能关联报告创建时的公告版本；已标为中断，未自动重试'
            current.status='interrupted'
            current.activity=activity_state('failed',reason)
            current.notes.append('未关联的自动报告不会被当作手动任务执行，也不会仅凭网址改绑到更新版本，避免重复调用模型或把旧任务记在新版本上。')
            self.imports._save(current)
        return False

    def scan(self):
        with self.imports.lock:reports=sorted(self.imports.reports.values(),key=creation_order)
        for report in reports:
            if report.status=='queued':
                # Reading the link and deciding what it means happen under the same lock a
                # retry holds for its whole write section, so a link read here is never a
                # stale snapshot taken while a retry was mid-flight.
                with self.lock:
                    if report.id in self._linking:continue
                    link=self.store.report_link(report.id)
                    if link:self.enqueue(report.id,*link)
                    elif report.origin=='automatic':self._recover_automatic(report)
                    else:self.enqueue(report.id)
            else:
                link=self.store.report_link(report.id)
                if link and report.status in {'finished','failed','interrupted'}:self._finalize(report,*link)
        # Two narrow flag reads: a malformed unrelated meta row must never stop scan() from
        # draining what is already queued, and the collector's --live tick keeps rewriting
        # live_enabled, so the durable hold has to be the pause flag instead.
        # Unlinked historical placeholders are not real active jobs. Retire them
        # before paid gates so publication-based retention can safely handle them.
        if self.automatic_notice_filter is not None:
            held_reason='仅保留原文，等待符合关注时间窗口'
            with self.store.connect() as db:
                held=[dict(row) for row in db.execute("SELECT * FROM notices WHERE status='interrupted' AND report_id IS NULL AND processing_reason=?",(held_reason,))]
            for row in held:
                if row['source_id'] in self.source_ids() and self.automatic_notice_filter(row):
                    historical=not self.automatic_report_allowed(row)
                    if historical and self.processed_legacy_notice(row):continue
                    self.store.report_state(row['id'],'needs_review' if historical else 'queued',
                                            'historical_backfill_text_only' if historical else None,fingerprint=row['fingerprint'])
            for row in self.store.pending_reports(self.source_ids()):
                if self.processed_legacy_notice(row) and not self.automatic_report_allowed(row):continue
                if not self.automatic_notice_filter(row):
                    self.store.report_state(row['id'],'interrupted',held_reason,fingerprint=row['fingerprint'])
                elif not self.automatic_report_allowed(row):
                    self.store.report_state(row['id'],'needs_review','historical_backfill_text_only',fingerprint=row['fingerprint'])
        if self.store.paid_paused():return
        active_ids=tuple(self.automatic_source_ids_provider()) if self.automatic_source_ids_provider else self.source_ids() if self.store.live_enabled() else ()
        if not active_ids:return
        if not self.generation_ready():
            self.problem='服务端尚未配置可用模型凭据；原文已保留，报告暂未生成。'
            return
        for row in self.store.pending_reports(active_ids):
            if self.automatic_notice_filter is not None and not self.automatic_notice_filter(row):continue
            # New-follow history is available as source text; following alone
            # does not authorize automatic paid generation for the backlog.
            # Explicit submit_notice and already linked reports retain their paths.
            if not self.automatic_report_allowed(row):continue
            try:self.submit_notice(row['id'])
            except FetchError as error:
                self.problem=str(error);break

    def start(self):
        if self.started:return
        self.owner=exclusive_worker(self.imports.root/'processing.lock');self.owner.__enter__()
        try:self.imports.reload_saved()
        except Exception:
            self.owner.__exit__(None,None,None);self.owner=None;raise
        self.started=True
        def run():
            try:
                while not self.stop_event.is_set():
                    try:
                        self.scan()
                        if not self.drain_once():self.stop_event.wait(1)
                    except Exception:
                        self.problem='处理服务存储暂不可用，已保存的记录仍保留。';self.stop_event.wait(2)
            finally:
                self.started=False
                if self.owner:self.owner.__exit__(None,None,None);self.owner=None
        self.thread=threading.Thread(target=run,name='campuspilot-report-queue',daemon=True);self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread:self.thread.join(timeout=310)

    def position(self,report_id):
        with self.jobs.mutex:return next((n+1 for n,job in enumerate(self.jobs.queue) if job[0]==report_id),None)

    def state(self):
        view=self._store or (CollectionStore(self.database,readonly=True) if Path(self.database).exists() else None)
        state=view.state() if view else {}
        pause=None
        if view:
            with view.connect() as db:pause=db.execute("SELECT value FROM meta WHERE key='report_pause_reason'").fetchone()
        reason=None
        if pause and state.get('paid_paused'):
            try:reason=json.loads(pause[0])
            except (TypeError,ValueError):reason=None
        limited=self.budget_wait()
        return {'running':self.started and bool(self.thread and self.thread.is_alive()),'queued':self.jobs.qsize(),'analyzing':self.current is not None,'paused':state.get('paid_paused',False) or limited,'reason':reason or ('今日模型请求已达限额，未处理报告保留排队，下一个北京时间日继续。' if limited else None if state.get('paid_paused') else self.problem)}
