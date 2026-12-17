import sqlite3

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from app.accounts.routes import COOKIE, body, reply, error, trusted
from app.accounts.service import AccountError


def subscriptions_router(service,accounts,manager,origin):
    router=APIRouter(prefix='/api/v1')

    @router.get('/sources')
    def sources():return reply(service.sources())

    @router.api_route('/me/sources',methods=['GET','DELETE'])
    @router.api_route('/me/follows',methods=['GET','PUT'])
    @router.api_route('/me/source-requests',methods=['GET','POST'])
    @router.post('/me/source-requests/confirm')
    @router.post('/me/source-requests/connect')
    @router.post('/me/source-requests/recheck')
    @router.api_route('/admin/source-requests',methods=['GET','PUT'])
    @router.post('/admin/source-requests/approve')
    async def private(request:Request):
        if not trusted(request,origin):return error(403,'untrusted_context')
        try:
            user=accounts.resolve(request.cookies.get(COOKIE))
            if not user:return error(401,'authentication_required','请先登录')
            owner=user['id'];path=request.url.path
            admin=path.startswith('/api/v1/admin/')
            if admin and user['role']!='admin':return error(403,'admin_required')
            if path.endswith('/me/sources'):
                if request.method=='GET':return reply(service.sources(owner))
                data=await body(request,('source_id',))
                return reply(await run_in_threadpool(manager.apply_change,owner,lambda:service.remove_source(owner,data['source_id'])))
            if path.endswith('/approve'):
                data=await body(request,('request_id',))
                await run_in_threadpool(service.approve,data['request_id'],owner)
                return reply(service.requests())
            if path.endswith('/recheck'):
                data=await body(request,('request_id',))
                if not service.verifier:return error(503,'verification_unavailable')
                await run_in_threadpool(service.verifier.enqueue,owner,data['request_id'],force=True)
                return reply(service.requests(owner))
            if path.endswith('/connect'):
                data=await body(request,('request_id',))
                return reply(await run_in_threadpool(manager.apply_change,owner,lambda:service.connect(owner,data['request_id'])))
            if path.endswith('/follows'):
                if request.method=='GET':return reply(service.follows(owner))
                data=await body(request,('source_ids',))
                return reply(await run_in_threadpool(manager.apply_change,owner,lambda:service.replace_follows(owner,data['source_ids'])))
            if path.endswith('/confirm'):
                data=await body(request,('request_id','source_id'))
                return reply(await run_in_threadpool(manager.apply_change,owner,lambda:service.confirm(owner,data['request_id'],data['source_id'])))
            if admin:
                if request.method=='GET':return reply(service.requests())
                data=await body(request,('request_id','status','source_id','message'))
                return reply(service.review(**data))
            if request.method=='GET':return reply(service.requests(owner))
            data=await body(request,('name','url','note'))
            return reply(service.submit(owner,**data),201)
        except AccountError as exc:return error(exc.status,exc.code)
        except (ValueError,OSError,sqlite3.Error):return error(503,'subscriptions_unavailable')

    return router
