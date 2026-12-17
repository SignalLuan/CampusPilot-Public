import sqlite3
from fastapi import APIRouter,Request
from fastapi.concurrency import run_in_threadpool
from app.accounts.routes import trusted,COOKIE,reply
from app.assistant.routes import body
from app.assistant.service import AssistantError
from .service import ActionError

def action_router(service,accounts,origin):
    router=APIRouter(prefix='/api/v1/actions')
    @router.api_route('/{path:path}',methods=['GET','POST','PATCH','DELETE'])
    async def dispatch(path:str,request:Request):
        try:
            if not service or not accounts:raise ActionError('account_mode_required',503)
            if not trusted(request,origin):raise ActionError('untrusted_context',403)
            user=accounts.resolve(request.cookies.get(COOKIE))
            if not user:raise ActionError('authentication_required',401)
            owner=user['id'];parts=path.split('/');method=request.method
            if path in ('drafts','projects') and method=='GET':return reply({'items':await run_in_threadpool(service.drafts if path=='drafts' else service.projects,owner)})
            if path=='drafts' and method=='POST':return reply(await run_in_threadpool(service.propose,owner,await body(request)),201)
            if len(parts)==2 and parts[0]=='drafts':
                if method=='GET':return reply(await run_in_threadpool(service.draft,owner,parts[1]))
                if method=='PATCH':
                    value=await body(request)
                    if set(value)!={'revision','changes'}:raise ActionError('invalid_draft')
                    return reply(await run_in_threadpool(service.edit,owner,parts[1],value['changes'],value['revision']))
            if len(parts)==3 and parts[0]=='drafts' and parts[2] in ('confirm','cancel') and method=='POST':
                value=await body(request)
                if set(value)!={'revision'}:raise ActionError('invalid_draft')
                return reply(await run_in_threadpool(service.confirm if parts[2]=='confirm' else service.cancel,owner,parts[1],value['revision']))
            if len(parts)==2 and parts[0]=='projects':
                if method=='GET':return reply(await run_in_threadpool(service.project,owner,parts[1]))
                if method=='DELETE':
                    await run_in_threadpool(service.delete_project,owner,parts[1]);return reply({'deleted':True})
            if len(parts)==2 and parts[0]=='tasks' and method=='PATCH':
                value=await body(request)
                if set(value)!={'revision','changes'}:raise ActionError('invalid_task')
                return reply(await run_in_threadpool(service.update_task,owner,parts[1],value['changes'],value['revision']))
            raise ActionError('action_not_found',404)
        except (ActionError,AssistantError) as error:return reply({'error':{'code':error.code}},error.status)
        except (OSError,sqlite3.Error,ValueError):return reply({'error':{'code':'actions_unavailable'}},503)
    return router
