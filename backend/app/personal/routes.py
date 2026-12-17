import json
import sqlite3

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from app.importing.routes import trusted_context
from app.accounts.routes import trusted as account_trusted, COOKIE


def reply(value, status=200):
    return JSONResponse(value, status_code=status, headers={'Cache-Control':'no-store','Vary':'Cookie'})


def error(status, code, message):
    return reply({'error':{'code':code, 'message':message}}, status)


def personal_router(service, *, accounts=None, owners=None, origin=None,local_opportunities=None):
    router = APIRouter(prefix='/api/v1/personal')

    @router.api_route('', methods=['GET', 'PUT', 'DELETE'])
    async def personal(request: Request):
        if not (account_trusted(request,origin) if accounts else trusted_context(request)):
            return error(403, 'untrusted_context', '仅允许本机页面访问个人信息')
        try:
            selected=service
            if accounts:
                user=accounts.resolve(request.cookies.get(COOKIE))
                if not user:return error(401,'authentication_required','请先登录')
                selected=owners.for_user(user['id'])
            async def respond(operation,*args):
                snapshot=await run_in_threadpool(operation,*args)
                if accounts:
                    follows=await run_in_threadpool(owners.subscriptions.follows,user['id'])
                    imported=await run_in_threadpool(owners.opportunities_for,user['id'])
                    snapshot={**snapshot,'followed_sources_count':len(follows['source_ids']),'imported_opportunities':imported}
                elif local_opportunities:
                    snapshot={**snapshot,'imported_opportunities':await run_in_threadpool(local_opportunities)}
                return reply(snapshot)
            if request.method == 'GET':
                return await respond(selected.get)
            if request.method == 'DELETE':
                return await respond(selected.delete)
            if request.headers.get('content-type','').split(';',1)[0].strip().lower() != 'application/json':
                return error(415, 'unsupported_media_type', '请使用JSON保存')
            data = bytearray()
            async for chunk in request.stream():
                data.extend(chunk)
                if len(data) > 128*1024:
                    return error(413, 'request_too_large', '填写内容过长，请精简后保存')
            try:
                value = json.loads(data)
                return await respond(selected.save,value)
            except (ValueError, TypeError, UnicodeError):
                return error(422, 'invalid_profile', '请填写文本，每项不超过2000字')
        except (OSError, sqlite3.Error, ValueError):
            return error(503, 'profile_unavailable', '个人信息暂时无法读取或保存，请稍后重试')

    return router
