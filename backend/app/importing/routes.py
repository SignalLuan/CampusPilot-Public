import json
import re
from urllib.parse import urlsplit

from fastapi import APIRouter, BackgroundTasks, Request, Response
from fastapi.responses import JSONResponse

from .fetch import FetchError
from .models import ImportReport
from .public import public_report, public_text, public_url
from app.accounts.routes import COOKIE, trusted as account_trusted


def error(status, code, message):
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}},
                        headers={'Cache-Control':'no-store','Vary':'Cookie'})


def trusted_context(request, origin=None):
    if origin is not None:
        return request.headers.get('origin')==origin and request.headers.get('sec-fetch-site')!='cross-site'
    try:
        host = urlsplit("http://" + request.headers.get("host", ""))
        if (host.hostname not in ("localhost", "127.0.0.1", "::1") or host.username or host.password
                or host.path or host.query or host.fragment or host.port == 0):
            return False
        origin = request.headers.get("origin")
        if origin is None:
            return True  # The local Next.js proxy is a server fetch without Origin.
        parsed = urlsplit(origin)
        return (parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1", "::1")
                and parsed.port in (3000, 3001, 8110, 8000, 8001) and not parsed.username and not parsed.password
                and parsed.path in ("", "/") and not parsed.query and not parsed.fragment)
    except ValueError:
        return False


def import_router(service,coordinator=None,*,accounts=None,origin=None):
    router = APIRouter(prefix="/api/v1/imports")

    def actor(request):
        if not account_trusted(request, origin):
            return None, error(403, 'untrusted_context', '请求来源未通过检查')
        try:
            user = accounts.resolve(request.cookies.get(COOKIE)) if accounts else None
        except (OSError, ValueError):
            return None, error(503, 'accounts_unavailable', '暂时无法读取登录状态')
        if user is None:
            return None, error(401, 'authentication_required', '请先登录后再导入或读取本人记录')
        return user, None

    @router.post("", status_code=202, response_model=ImportReport)
    async def create(request: Request, background: BackgroundTasks, response: Response):
        response.headers['Cache-Control'] = 'no-store'
        response.headers['Vary'] = 'Cookie'
        user = None
        if accounts is not None:
            user, denied = actor(request)
            if denied is not None:
                return denied
        elif not trusted_context(request):
            return error(403, "untrusted_context", "仅允许本机页面发起导入")
        if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
            return error(415, "unsupported_media_type", "导入请求必须使用application/json")
        # Stream-limit before JSON parsing, including requests without Content-Length.
        data = bytearray()
        async for chunk in request.stream():
            data.extend(chunk)
            if len(data) > 8192:
                return error(413, "request_too_large", "请求内容过大")
        try:
            value = json.loads(data)
            if not isinstance(value, dict) or set(value) != {"url"} or not isinstance(value["url"], str):
                raise ValueError
            report = service.create(value["url"],queued=coordinator is not None,owner_id=user['id'] if user else None)
        except FetchError as exc:
            return error(429 if exc.code == "busy" else 507 if exc.code == "storage_capacity" else 422, exc.code, str(exc))
        except (ValueError, TypeError):
            return error(422, "invalid_request", "请求参数无效")
        background.add_task(coordinator.submit_manual if coordinator else service.run, report.id)
        return public_report(report)

    @router.get("")
    def history(request: Request):
        user = None
        if accounts is not None:
            user, denied = actor(request)
            if denied is not None:
                return denied
        elif request.headers.get('sec-fetch-site') == 'cross-site' or not trusted_context(request):
            return error(403, 'untrusted_context', '仅允许本机页面读取导入历史')
        query = request.query_params
        try:
            if any(key not in {'offset', 'limit'} for key in query):
                raise ValueError
            if any(len(query.getlist(key)) != 1 or not re.fullmatch(r'[0-9]+', query[key])
                   for key in query):
                raise ValueError
            result = service.history(owner_id=user['id'] if user else None,
                                     offset=int(query.get('offset', '0')),
                                     limit=int(query.get('limit', '20')))
        except (ValueError, TypeError):
            return error(422, 'invalid_request', '请求参数无效')
        for item in result['items']:
            item['source_url'] = public_url(item['source_url'])
            if item['title'] is not None:
                item['title'] = public_text(item['title'])[:500]
        return JSONResponse(result, headers={'Cache-Control': 'no-store', 'Vary': 'Cookie'})

    @router.get("/{report_id}", response_model=ImportReport)
    def get(report_id: str, request: Request, response: Response):
        response.headers['Cache-Control'] = 'no-store'
        response.headers['Vary'] = 'Cookie'
        report = service.get(report_id)
        # Automatic collected reports are public. Owned manual reports remain
        # private even if account mode is accidentally disabled on a restart.
        if not (report and report.owner_id is None and report.origin == 'automatic') and (accounts is not None or report and report.owner_id is not None):
            user, denied = actor(request)
            if denied is not None:
                return denied
            if report and ((report.owner_id is not None and report.owner_id != user['id'])
                           or (report.owner_id is None and user['role'] != 'admin')):
                report = None
        return public_report(report) if report else error(404, "not_found", "未找到该导入记录")

    return router
