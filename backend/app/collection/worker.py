"""Fixed-account scheduler; project-owned public-page browser, no user browser control."""
import argparse
import json
import logging
import os
import hashlib
import uuid
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from app.collection.config import ARTICLES_PER_TICK, CALLS_PER_TICK, DAILY_CALL_LIMIT, INTERVAL_SECONDS, SOURCES
from app.collection.html import article_input, discover, canonical_article, website_input
from app.collection.website import listing_publications
from app.collection.store import CollectionStore
from app.collection.transport import fetch_html
from app.collection.window import day_start

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DB = ROOT / 'runtime_data/collector/collection.sqlite3'
logger = logging.getLogger(__name__)


def regular_path(path):
    path = Path(path).absolute()
    for parent in (path, *path.parents):
        if parent.is_symlink() or parent.is_junction():
            raise ValueError('path_not_allowed')
    return path


@contextmanager
def exclusive_worker(path):
    path = regular_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a+b') as handle:
        handle.seek(0, 2)
        if handle.tell() == 0:
            handle.write(b'0')
            handle.flush()
        handle.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ValueError('worker_already_running') from None
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == 'nt':
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle, fcntl.LOCK_UN)


class ExtractionRunner:
    def __init__(self, root=ROOT):
        self.root = Path(root)

    def __call__(self, job):
        directory = self.root / 'data/samples' / input_slug(job)
        try:
            result = subprocess.run(['pwsh', '-NoLogo', '-NoProfile', '-File', str(self.root / 'scripts/Invoke-CampusPilotExtraction.ps1'), '-SampleDirectory', str(directory), '-Live'],
                                    cwd=self.root, capture_output=True, text=True, encoding='utf-8-sig', timeout=240,
                                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
            summary = json.loads(result.stdout.strip())
            if summary['status'] not in {'validated', 'needs_review', 'failed'}:
                raise ValueError('invalid_runner_summary')
            run_dir = Path(summary['run_directory']) if summary.get('run_directory') else None
            per_input_errors={'public_input_invalid','source_hash_invalid','path_not_allowed'}
            output = {'status': summary['status'], 'error_code': summary.get('error_code'), 'pause': result.returncode not in (0, 2) and summary.get('error_code') not in per_input_errors}
            if run_dir:
                run_dir = regular_path(run_dir)
                if not run_dir.is_relative_to((self.root / 'runtime_data/deepseek').absolute()):
                    raise ValueError('invalid_runner_path')
                output['run_directory'] = str(run_dir)
                report_file = run_dir / 'validation_report.json'
                model_file = run_dir / 'model_output.json'
                if report_file.is_file() and model_file.is_file():
                    report = json.loads(report_file.read_text(encoding='utf-8-sig'))
                    extraction = json.loads(model_file.read_text(encoding='utf-8-sig'))
                    output['extraction'] = extraction
                    output['core_passed'] = report.get('schema_valid') is True and report.get('core_validation', {}).get('mechanical_passed') is True
            return output
        except Exception:
            # Never print child stderr/stdout, HTTP payloads, credential values or exception text.
            return {'status': 'interrupted', 'error_code': 'runner_interrupted', 'pause': True}


def input_slug(job):
    return 'AUTO_' + job['id'] + '_' + job['fingerprint'][:16]


class Collector:
    def __init__(self, store, root=ROOT, *, sources=SOURCES, fetcher=fetch_html, extractor=None,
                 interval=INTERVAL_SECONDS, article_limit=ARTICLES_PER_TICK, clock=None, recent_only=False, start_at=None, discovery_complete=True, historical_before=None):
        self.store, self.root, self.sources = store, Path(root), sources
        self.fetcher, self.extractor = fetcher, extractor
        self.interval, self.article_limit = interval, article_limit
        self.recent_only,self.start_at,self.discovery_complete=recent_only,start_at,discovery_complete
        self.historical_before=datetime.fromisoformat(historical_before) if isinstance(historical_before,str) else historical_before
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def snapshot(self, job, prepared):
        directory = regular_path(self.root / 'data/samples' / input_slug(job))
        directory.parent.mkdir(parents=True, exist_ok=True)
        if directory.exists():
            try:
                metadata=json.loads((directory/'source_metadata.json').read_text(encoding='utf-8'))
                valid=(hashlib.sha256((directory/'source.txt').read_bytes()).hexdigest()==job['fingerprint'] and hashlib.sha256((directory/'source.html').read_bytes()).hexdigest()==metadata['raw_sha256'])
                if valid:return
            except (OSError,ValueError,KeyError):pass
            quarantine=regular_path(self.root/'runtime_data/collector/quarantine'/str(uuid.uuid4()))
            quarantine.parent.mkdir(parents=True,exist_ok=True)
            if not directory.resolve().is_relative_to(self.root.resolve()) or not quarantine.resolve().is_relative_to(self.root.resolve()):raise ValueError('path_not_allowed')
            directory.rename(quarantine)
        stage=regular_path(self.root/'runtime_data/collector/staging'/str(uuid.uuid4()))
        stage.mkdir(parents=True)
        (stage / 'source.html').write_bytes(prepared['html'].encode('utf-8'))
        (stage / 'source.txt').write_bytes(prepared['text'].encode('utf-8'))
        (stage / 'source_metadata.json').write_text(json.dumps(prepared['metadata'], ensure_ascii=False, indent=2), encoding='utf-8')
        for attempt in range(6):
            try:
                stage.rename(directory)
                break
            except PermissionError as exc:
                # Readers of staged children can briefly block directory publication on Windows.
                # Keep these same staged bytes; never repeat fetching or extraction.
                if os.name != 'nt' or getattr(exc, 'winerror', None) not in (5, 32):
                    raise
                if attempt == 5:
                    logger.warning('Snapshot publication failed after 6 attempts (winerror=%s)', exc.winerror)
                    raise
                time.sleep(0.01 * 2 ** attempt)  # At most 0.31 seconds total waiting.

    def _candidate_urls(self,source,allowance):
        seen=set()
        while True:
            batch=[url for url in self.store.candidates(source, -1) if url not in seen]
            if not batch:return
            for url in batch:
                if allowance>=0 and len(seen)>=allowance:return
                seen.add(url)
                yield url

    def tick(self, now, *, live=False, record_global_state=True):
        if record_global_state:
            self.store.set_meta('heartbeat', now.isoformat())
            self.store.set_meta('live_enabled', live)
        remaining = self.article_limit if self.article_limit is not None else float('inf')
        due_sources = [source for source in self.sources if self.store.source_due(source, now)]
        for index, source in enumerate(due_sources):
            if remaining <= 0:
                break  # Leave unvisited sources due; never mark an unperformed check successful.
            allowance = -1 if self.article_limit is None else min(2, max(1, remaining // (len(due_sources)-index)))
            windows=None;lower=None;backfill_before=None
            if self.recent_only:
                from app.collection.window import CollectionWindow,publication_in_window
                windows=CollectionWindow(self.store)
                requested=self.start_at
                if requested is None and source.initial_backfill_days:
                    key='public_backfill_before:'+source.id
                    with self.store.connect() as db:
                        existing=db.execute('SELECT start_at FROM collection_windows WHERE source_id=?',(source.id,)).fetchone()
                        saved=db.execute('SELECT value FROM meta WHERE key=?',(key,)).fetchone()
                    if saved:backfill_before=json.loads(saved[0])
                    elif existing:backfill_before=(datetime.fromisoformat(existing[0])+timedelta(days=source.initial_backfill_days-1)).date().isoformat()
                    else:backfill_before=day_start(now).date().isoformat()
                    if not saved:self.store.set_meta(key,backfill_before)
                    if not existing:requested=day_start(now)-timedelta(days=source.initial_backfill_days-1)
                lower=windows.begin(source.id,now,requested)
            try:
                listing_error=None
                publications={}
                try:
                    listing_html = self.fetcher(source.list_url, source)
                    urls = discover(listing_html, source)
                    if source.web_profile and not source.allow_wechat:
                        from dataclasses import replace
                        external=[u for u in discover(listing_html,replace(source,allow_wechat=True)) if urlsplit(u).hostname=='mp.weixin.qq.com']
                        if external:
                            self.store.discover(source,external,now)
                            for url in external:self.store.candidate_done(url,now,'wechat_external_unread',source_id=source.id)
                            listing_error='wechat_external_unread'
                    publications = listing_publications(listing_html, source, canonical_article)
                    if not urls and not self.recent_only:raise ValueError('listing_unavailable')
                except Exception as error:
                    allowed={'wechat_client_required','wechat_verification_required','browser_unavailable','authentication_required','tls_unavailable'}
                    listing_error=str(error) if str(error) in allowed else 'listing_unavailable'
                    urls=[]
                urls=list(dict.fromkeys([*urls,*source.seed_urls]))
                known=self.store.candidates(source,allowance)
                if not urls and not known:
                    self.store.checked(source,now,self.interval,listing_error)
                    if windows and not listing_error and self.discovery_complete:windows.complete(source.id,now)
                    continue
                self.store.discover(source, urls, now)
                errors = 0
                article_error=None
                for url in self._candidate_urls(source, allowance):
                    remaining -= 1
                    try:
                        html = self.fetcher(url, source)
                        publication = publications.get(url)
                        if windows and urlsplit(url).hostname != 'mp.weixin.qq.com':
                            metadata = website_input(html, '', url, source, publication)['metadata']
                            accepted = publication_in_window(metadata,lower,now)
                            if accepted is None:raise ValueError('publication_date_unknown')
                            if not accepted:
                                self.store.candidate_done(url,now,'outside_collection_window',source_id=source.id)
                                continue
                        prepared = article_input(html, url, source, publication=publication)
                        if windows:
                            accepted=publication_in_window(prepared['metadata'],lower,now)
                            if accepted is None:raise ValueError('publication_date_unknown')
                            if not accepted:
                                self.store.candidate_done(url,now,'outside_collection_window',source_id=source.id)
                                continue
                        if ((self.historical_before and prepared['metadata']['published_date']<self.historical_before.date().isoformat())
                                or (backfill_before and prepared['metadata']['published_date']<backfill_before)):
                            prepared['metadata']['initial_follow_backfill']=True
                        old=self.store.get(hashlib.sha256(url.encode()).hexdigest()[:32])
                        if old:
                            old_directory=regular_path(self.root/'data/samples'/input_slug(old))
                            if (old_directory/'source.html').is_file() and (old_directory/'source.txt').is_file():
                                old_prepared=article_input((old_directory/'source.html').read_text(encoding='utf-8'),url,source,publication=publication)
                                old_text=(old_directory/'source.txt').read_bytes()
                                if old_prepared['text']==prepared['text'] and hashlib.sha256(old_text).hexdigest()==old['fingerprint']:
                                    prepared['text']=old_text.decode('utf-8')
                                    prepared['metadata']['input_text_sha256']=old['fingerprint']
                        job={'id':hashlib.sha256(url.encode()).hexdigest()[:32],'fingerprint':hashlib.sha256(prepared['text'].encode()).hexdigest()}
                        self.snapshot(job, prepared)
                        self.store.save_document(source, url, prepared, now)
                        if source.allow_wechat:
                            linked_wechat = [link for link in discover(html, source) if link.startswith('https://mp.weixin.qq.com/')]
                            self.store.discover(source, linked_wechat, now)
                        self.store.candidate_done(url, now, source_id=source.id)
                    except Exception as error:
                        allowed={'wechat_client_required','wechat_verification_required','account_mismatch','account_unverified','browser_unavailable','publication_date_unknown','authentication_required','tls_unavailable','redirect_blocked'}
                        code=str(error) if str(error) in allowed else 'article_unavailable'
                        if code!='account_mismatch':
                            errors += 1
                            article_error=code
                        self.store.candidate_done(url, now, code, source_id=source.id)
                self.store.checked(source, now, self.interval, listing_error or article_error)
                if windows and not listing_error and not article_error and self.discovery_complete:windows.complete(source.id,now)
            except Exception:
                self.store.checked(source, now, self.interval, 'listing_unavailable')
        if live and self.extractor and self.store.paid_due(now):
            self.store.set_meta('next_extraction', (now + timedelta(seconds=self.interval)).isoformat())
            for _ in range(CALLS_PER_TICK):
                job = self.store.reserve_attempt(self.clock(), daily_limit=DAILY_CALL_LIMIT,source_ids=tuple(s.id for s in self.sources) or None)
                if not job:
                    break
                try:
                    result = self.extractor(job)
                except Exception:
                    result = {'status': 'interrupted', 'error_code': 'runner_interrupted', 'pause': True}
                self.store.finish_attempt(job['id'], result, datetime.now(timezone.utc))
        if record_global_state:self.store.set_meta('heartbeat', datetime.now(timezone.utc).isoformat())
        return self.store.state()


def main():
    parser = argparse.ArgumentParser(description='CampusPilot fixed-source collector; default is one fetch-only check.')
    parser.add_argument('--watch', action='store_true', help='Stay running; inspect due times every 60 seconds.')
    parser.add_argument('--live', action='store_true', help='Enable bounded paid extraction of queued documents.')
    parser.add_argument('--resume-paid', action='store_true', help='Explicitly clear the persistent paid-extraction pause.')
    parser.add_argument('--check-now',action='store_true',help='Recheck current public sources without resetting paid attempts or quota.')
    parser.add_argument('--stop',action='store_true',help='Ask the project worker to stop after its current operation.')
    args = parser.parse_args()
    stop_file=regular_path(ROOT/'runtime_data/collector/stop.request')
    if args.stop:
        stop_file.parent.mkdir(parents=True,exist_ok=True);stop_file.write_text('stop',encoding='utf-8');return
    try:
        with exclusive_worker(ROOT / 'runtime_data/collector/worker.lock'):
            if stop_file.exists():stop_file.unlink()
            store = CollectionStore(regular_path(DEFAULT_DB))
            store.apply_interval(INTERVAL_SECONDS,datetime.now(timezone.utc))
            store.set_meta('watch_enabled', args.watch)
            store.set_meta('worker_pid',os.getpid())
            store.recover_interrupted(datetime.now(timezone.utc))
            if args.resume_paid:
                store.set_meta('paid_paused', False)
            if args.check_now:
                with store.connect() as db:
                    db.executemany('UPDATE sources SET next_check=? WHERE id=?',[(datetime.now(timezone.utc).isoformat(),source.id) for source in SOURCES])
            # API-owned unified report queue processes new saved versions immediately.
            # This process only discovers and persists sources; it never runs a second model pipeline.
            collector = Collector(store,sources=tuple(s for s in SOURCES if not s.wechat_only),article_limit=None,recent_only=True)
            try:
                while not stop_file.exists():
                    now = datetime.now(timezone.utc)
                    state = collector.tick(now, live=args.live)
                    print(json.dumps({'checked_at': now.isoformat(), 'documents': len(store.list_items()), **state}, ensure_ascii=False), flush=True)
                    if not args.watch:break
                    time.sleep(60)
            finally:
                store.set_meta('watch_enabled',False)
    except KeyboardInterrupt:
        return
    except Exception:
        print(json.dumps({'error_code': 'collector_unavailable'}), flush=True)
        raise SystemExit(1) from None


if __name__ == '__main__':
    main()
