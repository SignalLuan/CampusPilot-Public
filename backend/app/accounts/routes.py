import json
import sqlite3
from urllib.parse import urlsplit

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response

from .service import AccountError, SESSION_SECONDS

COOKIE='campuspilot_session'


def reply(value,status=200):
    return JSONResponse(value,status_code=status,headers={'Cache-Control':'no-store','Vary':'Cookie'})


def error(status,code,message='请求无法完成，请检查输入或稍后重试'):
    return reply({'error':{'code':code,'message':message}},status)


def validate_origin(origin):
    if not isinstance(origin,str):raise ValueError('auth_origin_required')
    p=urlsplit(origin)
    if p.scheme not in ('http','https') or not p.hostname or p.username or p.password or p.path or p.query or p.fragment or p.port==0:
        raise ValueError('invalid_auth_origin')
    if p.scheme=='http' and p.hostname not in ('localhost','127.0.0.1','::1'):
        raise ValueError('https_required')
    return origin


def trusted(request,origin):
    if request.headers.get('sec-fetch-site')=='cross-site':return False
    received=request.headers.get('origin')
    # Server proxy forwards a validated explicit origin. No arbitrary forwarded-host trust.
    return received==origin


async def body(request,expected,optional=(),limit=8192):
    if request.headers.get('content-type','').split(';')[0].strip().lower()!='application/json':
        raise AccountError('unsupported_media_type',415)
    data=bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data)>limit:raise AccountError('request_too_large',413)
    try:value=json.loads(data)
    except (ValueError,UnicodeError):raise AccountError('invalid_request') from None
    if not isinstance(value,dict) or not set(expected)<=set(value) or not set(value)<=set(expected)|set(optional):raise AccountError('invalid_request')
    return value


def account_router(accounts,origin):
    router=APIRouter(prefix='/api/v1')

    @router.api_route('/auth/session',methods=['GET','POST','DELETE'])
    @router.post('/auth/register')
    async def session(request:Request):
        if accounts is None:
            return reply({'mode':'local','user':None}) if request.method=='GET' else error(404,'accounts_disabled')
        if not trusted(request,origin):return error(403,'untrusted_context')
        token=request.cookies.get(COOKIE)
        try:
            if request.method=='GET':
                user=accounts.resolve(token)
                return reply({'mode':'accounts','user':user})
            if request.method=='DELETE':
                accounts.logout(token)
                response=reply({'mode':'accounts','user':None})
                response.delete_cookie(COOKIE,path='/',httponly=True,secure=origin.startswith('https:'),samesite='strict')
                return response
            registration=request.url.path.endswith('/register')
            value=await body(request,('username','password'),('invite',) if registration else ())
            if not accounts.consume_attempt('register' if registration else 'login',limit=10):return error(429,'rate_limited')
            if registration:
                user=await run_in_threadpool(accounts.register,value['username'],value['password'],value.get('invite'))
            else:
                user=await run_in_threadpool(accounts.login,value['username'],value['password'])
            token=accounts.create_session(user['id'])
            user=accounts.resolve(token)
            response=reply({'mode':'accounts','user':user},201 if registration else 200)
            response.set_cookie(COOKIE,token,max_age=SESSION_SECONDS,path='/',httponly=True,secure=origin.startswith('https:'),samesite='strict')
            return response
        except AccountError as exc:return error(exc.status,exc.code)
        except (OSError,sqlite3.Error,ValueError):return error(503,'accounts_unavailable')

    @router.post('/auth/profile')
    @router.get('/auth/avatar')
    async def profile(request:Request):
        if accounts is None:return error(404,'accounts_disabled')
        if not trusted(request,origin):return error(403,'untrusted_context')
        token=request.cookies.get(COOKIE)
        try:
            user=accounts.resolve(token)
            if not user:return error(401,'authentication_required','请先登录')
            if request.method=='GET':
                image=accounts.profile_avatar(user['id'])
                if image is None:return error(404,'avatar_not_found')
                return Response(image,media_type='image/png',headers={'Cache-Control':'no-store','Vary':'Cookie','X-Content-Type-Options':'nosniff'})
            value=await body(request,('nickname',),('avatar',),limit=524288)
            await run_in_threadpool(accounts.update_profile,user['id'],value)
            return reply({'mode':'accounts','user':accounts.resolve(token)})
        except AccountError as exc:return error(exc.status,exc.code)
        except (OSError,sqlite3.Error,ValueError):return error(503,'accounts_unavailable')

    @router.api_route('/favorites',methods=['GET','POST'])
    async def favorites(request:Request):
        if accounts is None:return error(404,'accounts_disabled')
        if not trusted(request,origin):return error(403,'untrusted_context')
        try:
            user=accounts.resolve(request.cookies.get(COOKIE))
            if not user:return error(401,'authentication_required','请先登录')
            value=await body(request,('keys',)) if request.method=='POST' else None
            return reply(accounts.favorites(user['id'],value['keys'] if value else None))
        except AccountError as exc:return error(exc.status,exc.code)
        except (OSError,ValueError,sqlite3.Error):return error(503,'favorites_unavailable')

    return router
