import json
import re
import sqlite3
from pathlib import Path
from datetime import date

from fastapi import APIRouter, HTTPException, Query, Request
from app.importing.routes import trusted_context
from app.importing.fetch import FetchError
from app.importing.public import public_report

from app.collection.config import INTERVAL_SECONDS, SOURCES
from app.collection.store import CollectionStore


RETRY_REFUSALS = {
    'link_changed': (409, '公告关联已变化；未重新绑定，也未创建报告'),
    'version_changed': (409, '公告版本已变化；未按旧版本重试'),
    'not_retryable': (409, '该记录当前不是失败或中断状态，未创建重试报告'),
    'busy': (409, '该记录仍在排队或处理，未重复创建报告'),
    'paused': (409, '付费队列已暂停；请先处理暂停原因，未创建报告'),
    'not_found': (404, '未找到该公告'),
    'generation_unavailable': (503, '服务进程未配置模型凭据；未创建报告，也未调用模型'),
    'storage_capacity': (507, '本机报告存储已达容量限制；未删除已有记录'),
}


def refusal(code):
    status, message = RETRY_REFUSALS.get(code, (409, '请求无法处理'))
    return json_response(status, code, message)


def json_response(status, code, message):
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=status, content={'error': {'code': code, 'message': message}})


def collection_router(database: Path,coordinator=None,*,public_feed=None,sources_provider=None,auth_origin=None):
    router = APIRouter(prefix='/api/v1/updates')

    def store():
        for path in (database, *database.parents):
            if path.is_symlink() or path.is_junction():
                raise HTTPException(503)
        return CollectionStore(database, readonly=True) if database.exists() else None

    def present(db,item_id,detail=False):
        item=db.public_item(item_id,detail=detail)
        row=db.get(item_id)
        if item is None or row is None:return None
        report=coordinator.imports.get(row.get('report_id')) if coordinator and row.get('report_id') else None
        if report is not None and report.owner_id is not None:
            # A mistaken collection link must never publish a private import.
            report = None
            row = {**row, 'report_id': None}
        item.update({'report_id':row.get('report_id'),'processing_reason':row.get('processing_reason'),'queue_position':coordinator.position(row.get('report_id')) if coordinator else None})
        projected=public_report(report) if report else None
        item['schedule_preview']=[entry['text'] for section in projected['activity']['sections'] if section['id']=='schedule' for entry in (section.get('key_points') or section['items'])][:2] if projected and projected['activity'] and projected['activity']['status']=='ready' else []
        if detail:item['report']=projected
        return item

    @router.get('')
    def listing(request: Request, offset: int = Query(0, ge=0), limit: int = Query(200, ge=1, le=200)):
        try:
            db = store()
            active_sources=tuple(sources_provider()) if sources_provider else SOURCES
            active_ids=tuple(s.id for s in active_sources)
            state = db.state(source_ids=active_ids) if db else {'paid_paused': False, 'heartbeat': None, 'live_enabled': False, 'watch_enabled': False, 'sources': [], 'unread_candidates': 0, 'failed_candidates': 0}
            recorded = {s['id']: s for s in state['sources']}
            state['sources'] = [recorded.get(s.id, {'id': s.id, 'name': s.name, 'url': s.list_url, 'last_checked': None, 'next_check': None, 'error_code': None}) for s in active_sources]
            full_total = db.count_items(source_ids=active_ids) if db else 0
            if public_feed is not None and full_total > 10000:raise OSError('public_feed_too_large')
            rows = db.list_items(source_ids=active_ids, limit=10000 if public_feed is not None else limit,
                                 offset=0 if public_feed is not None else offset) if db else []
            items = [present(db,row['id']) for row in rows]
            def envelope(value, all_total):
                return {**value, 'total': all_total if ('offset' in request.query_params or 'limit' in request.query_params) else len(value['items']),
                        'pagination': {'offset': offset, 'limit': limit, 'total': all_total,
                                       'has_more': offset + len(value['items']) < all_total}}
            state['processing']=coordinator.state() if coordinator else {'running':False,'queued':0,'analyzing':False}
            if public_feed is not None:
                shared=public_feed.listing()
                combined={item['id']:item for item in [*items,*shared['items']]}
                def published(item):
                    raw=item.get('published_date')
                    if not isinstance(raw,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',raw.strip()):return ''
                    try:return date.fromisoformat(raw.strip()).isoformat()
                    except ValueError:return ''
                # Match the store's calendar date, discovery time and opaque-id order.
                combined_items=sorted(combined.values(),key=lambda item:item['id'])
                combined_items.sort(key=lambda item:item.get('first_seen',''),reverse=True)
                combined_items.sort(key=published,reverse=True)
                original=shared.get('state',{})
                original_sources=original.get('sources',[])
                original_ids={s['id'] for s in original_sources}
                merged_state={**original,'sources':[*original_sources,*[s for s in state['sources'] if s['id'] not in original_ids]]}
                upstream=original.get('processing',{});local=state['processing']
                merged_state['processing']={'running':bool(upstream.get('running') or local.get('running')),'queued':upstream.get('queued',0)+local.get('queued',0),
                    'analyzing':bool(upstream.get('analyzing') or local.get('analyzing')),'paused':bool(upstream.get('paused') or local.get('paused')),
                    'reason':'；'.join(dict.fromkeys(r for r in (upstream.get('reason'),local.get('reason')) if r)) or None}
                registered_ids=tuple(s.id for s in active_sources if s.id not in {s.id for s in SOURCES})
                local_counts=db.state(source_ids=registered_ids) if db and registered_ids else {}
                for field in ('unread_candidates','failed_candidates','skipped_candidates'):merged_state[field]=original.get(field,0)+local_counts.get(field,0)
                return envelope({**shared,'items':combined_items[offset:offset+limit],'state':merged_state},len(combined_items))
            return envelope({'mode': 'automatically_collected', 'items': items, 'schedule': {'interval_seconds': INTERVAL_SECONDS, 'daily_call_limit': None}, 'state': state},full_total)
        except (OSError, ValueError, sqlite3.Error, KeyError):
            raise HTTPException(503) from None

    @router.post('/{item_id}/retry', status_code=202)
    async def retry(item_id: str, request: Request):
        if public_feed is not None:return json_response(403,'shared_feed_readonly','共享公告只读；请由原采集任务处理。')
        # One explicit, version-bound retry. GET and refresh never reach this code.
        from app.processing import RetryError
        if coordinator is None or not re.fullmatch(r'[a-f0-9]{32}', item_id):
            raise HTTPException(404)
        if not trusted_context(request,auth_origin):
            return json_response(403, 'untrusted_context', '仅允许本机页面发起重试')
        if request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json':
            return json_response(415, 'unsupported_media_type', '重试请求必须使用application/json')
        data = bytearray()
        async for chunk in request.stream():
            data.extend(chunk)
            if len(data) > 8192:
                return json_response(413, 'request_too_large', '请求内容过大')
        try:
            value = json.loads(data)
            if not isinstance(value, dict) or set(value) != {'expected_report_id', 'expected_fingerprint'}:
                raise ValueError
            report_id = value['expected_report_id']
            fingerprint = value['expected_fingerprint']
            if not isinstance(report_id, str) or not re.fullmatch(r'[a-f0-9]{32}', report_id):
                raise ValueError
            if not isinstance(fingerprint, str) or not re.fullmatch(r'[a-f0-9]{64}', fingerprint):
                raise ValueError
        except (ValueError, TypeError):
            return json_response(422, 'invalid_request', '请求参数无效')
        try:
            report = coordinator.retry_notice(item_id, report_id, fingerprint)
        except RetryError as error:
            return refusal(error.code)
        return public_report(report)

    @router.get('/{item_id}')
    def detail(item_id: str):
        if not re.fullmatch(r'[a-f0-9]{32}', item_id):
            raise HTTPException(404)
        try:
            db = store()
            row=db.get(item_id) if db else None
            active_sources=tuple(sources_provider()) if sources_provider else SOURCES
            if row is not None and row['source_id'] not in {s.id for s in active_sources}:raise HTTPException(404)
            if row is None and public_feed is not None:return public_feed.detail(item_id)
            item = present(db,item_id,detail=True) if db else None
            if item is None:
                raise HTTPException(404)
            return item
        except (OSError, ValueError, sqlite3.Error, KeyError):
            raise HTTPException(503) from None

    return router
