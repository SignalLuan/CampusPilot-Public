"""Same-origin, authenticated assistant API. Bodies never select an owner."""
import json
import sqlite3

from fastapi import APIRouter,Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response

from app.accounts.routes import trusted,COOKIE,reply
from .service import AssistantError
from .live import live_response
from .images import MESSAGE_BODY_BYTES


async def body(request,*,limit=16384):
    if request.headers.get('content-type','').split(';')[0].lower()!='application/json':raise AssistantError('json_required',415)
    raw=bytearray()
    async for chunk in request.stream():
        if len(raw)+len(chunk)>limit:raise AssistantError('request_too_large',413)
        raw.extend(chunk)
    try:value=json.loads(raw)
    except (ValueError,UnicodeError):raise AssistantError('invalid_request') from None
    if not isinstance(value,dict):raise AssistantError('invalid_request')
    return value


def assistant_router(service,accounts,origin):
    router=APIRouter(prefix='/api/v1/assistant')

    @router.api_route('/{path:path}',methods=['GET','POST','PATCH','DELETE'])
    async def dispatch(path:str,request:Request):
        try:
            if service is None or accounts is None:raise AssistantError('account_mode_required',503)
            if not trusted(request,origin):raise AssistantError('untrusted_context',403)
            user=accounts.resolve(request.cookies.get(COOKIE))
            if user is None:raise AssistantError('authentication_required',401)
            owner=user['id'];parts=path.split('/')
            if path=='notice-status' and request.method=='GET':
                return reply(await run_in_threadpool(service.source_status,request.query_params.getlist('notice'),owner))
            if path=='notices' and request.method=='GET':
                selected=request.query_params.getlist('notice')
                if selected:
                    documents=await run_in_threadpool(service._documents,selected,owner=owner)
                    return reply({'items':[{k:d[k] for k in ('key','title','href','url','fingerprint')} for d in documents],'total':len(documents)})
                return reply(await run_in_threadpool(service.resolve.listing,request.query_params.get('q',''),owner=owner))
            if path=='conversations':
                if request.method=='GET':return reply({'items':await run_in_threadpool(service.list,owner)})
                if request.method=='POST':
                    value=await body(request)
                    if set(value)!={'notice_ids'}:raise AssistantError('invalid_request')
                    return reply(await run_in_threadpool(service.create,owner,value['notice_ids']),201)
            if len(parts)==4 and parts[0]=='conversations' and parts[2]=='images' and request.method=='GET':
                image=await run_in_threadpool(service.image,owner,parts[1],parts[3])
                return Response(image['data'],media_type=image['content_type'],headers={
                    'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff',
                    'Content-Disposition':'inline','Vary':'Cookie'})
            if len(parts) in (2,3) and parts[0]=='conversations':
                chat=parts[1]
                if len(parts)==2:
                    if request.method=='GET':
                        cursor=request.query_params.get('before')
                        if cursor is not None and (not cursor.isascii() or not cursor.isdigit() or len(cursor)>19):raise AssistantError('invalid_cursor')
                        return reply(await run_in_threadpool(service.get,owner,chat,before=int(cursor) if cursor else None))
                    if request.method=='PATCH':return reply(await run_in_threadpool(service.update,owner,chat,await body(request)))
                    if request.method=='DELETE':
                        await run_in_threadpool(service.delete,owner,chat);return reply({'deleted':True})
                elif request.method=='POST':
                    value=await body(request,limit=MESSAGE_BODY_BYTES if parts[2] in ('messages','stream') else 16384)
                    if parts[2]=='stream' and {'text','request_id','expected_revision'}<=set(value) and set(value)<={'text','request_id','expected_revision','intent','images','thinking'}:
                        if type(value['expected_revision']) is not int or value['expected_revision']<1:raise AssistantError('invalid_revision')
                        turn=await run_in_threadpool(service.begin_direct,owner,chat,value['request_id'],value['text'],expected_revision=value['expected_revision'],intent=value.get('intent','chat'),images=value.get('images'),thinking=value.get('thinking',False))
                        return live_response(service,owner,chat,turn,request)
                    if parts[2]=='messages' and {'text','request_id','expected_revision'}<=set(value) and set(value)<={'text','request_id','expected_revision','intent','images','thinking'}:
                        if type(value['expected_revision']) is not int or value['expected_revision']<1:raise AssistantError('invalid_revision')
                        return reply(await run_in_threadpool(service.send,owner,chat,value['request_id'],value['text'],expected_revision=value['expected_revision'],intent=value.get('intent','chat'),images=value.get('images'),thinking=value.get('thinking',False)),202)
                    if parts[2]=='cancel' and value=={}:
                        return reply(await run_in_threadpool(service.cancel,owner,chat))
            raise AssistantError('not_found',404)
        except AssistantError as error:
            return reply({'error':{'code':error.code}},error.status)
        except (OSError,ValueError,sqlite3.Error):
            return reply({'error':{'code':'assistant_unavailable'}},503)
    return router
