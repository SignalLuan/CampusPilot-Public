import json
import sqlite3

from app.main import create_app
from conftest import ASGIClient, SCHEMA_PATH
from test_personal_matching import profile

ORIGIN = 'http://127.0.0.1:3104'


def test_flexible_usernames_and_six_character_password_roundtrip(public_data,tmp_path):
    app,api=setup(public_data,tmp_path)
    for name in ['中','小 明🌟!','x']:
        invite=app.state.account_service.issue_invite()
        registered=api.post('/api/v1/auth/register',json={'username':name,'password':'abc123','invite':invite},headers=headers())
        assert registered.status_code==201, registered.text
        logged_in=api.post('/api/v1/auth/session',json={'username':' '+name+' ','password':'abc123'},headers=headers())
        assert logged_in.status_code==200
        assert logged_in.json()['user']['username']==name
    invite=app.state.account_service.issue_invite()
    for name,secret in [('短密码','12345'),('   ','abc123'),('bad\nname','abc123')]:
        response=api.post('/api/v1/auth/register',json={'username':name,'password':secret,'invite':invite},headers=headers())
        assert response.status_code==422


def setup(public_data, tmp_path):
    public_data.add()
    app = create_app(catalog_path=public_data.catalog_path, data_root=public_data.data_root,
                     schema_path=SCHEMA_PATH, accounts_db_path=tmp_path/'accounts.sqlite3',
                     auth_origin=ORIGIN)
    return app, ASGIClient(app)


def headers(cookie=None, origin=ORIGIN):
    return {'host':'127.0.0.1:8004', 'origin':origin,
            **({'cookie':cookie} if cookie else {})}


def register(app, api, name):
    invite = app.state.account_service.issue_invite()
    r = api.post('/api/v1/auth/register', json={'username':name,'password':'TestPassword_12345','invite':invite},headers=headers())
    assert r.status_code == 201, r.text
    return r, r.headers['set-cookie'].split(';',1)[0]


def test_accounts_isolate_profiles_favorites_and_do_not_claim_legacy(public_data,tmp_path):
    app,api=setup(public_data,tmp_path)
    legacy=app.state.personal_service
    legacy.save(profile(goals='legacy-private'))
    a,ca=register(app,api,'student-a');b,cb=register(app,api,'student-b')
    assert a.json()['user']['id'] != b.json()['user']['id']
    assert api.get('/api/v1/personal',headers=headers()).status_code==401
    assert api.get('/api/v1/personal',headers=headers(ca)).json()['profile'] is None
    assert api.request('PUT','/api/v1/personal',json=profile(goals='only-a'),headers=headers(ca)).status_code==200
    assert api.request('PUT','/api/v1/personal',json=profile(goals='only-b'),headers=headers(cb)).status_code==200
    assert api.get('/api/v1/personal?user_id='+b.json()['user']['id'],headers=headers(ca)).json()['profile']['goals']=='only-a'
    assert api.post('/api/v1/favorites',json={'keys':['reference_001','abc123']},headers=headers(ca)).json()['ids']==['reference_001','abc123']
    assert api.get('/api/v1/favorites',headers=headers(cb)).json()=={'ids':[]}
    assert api.request('DELETE','/api/v1/personal',headers=headers(ca)).json()['profile'] is None
    assert api.get('/api/v1/personal',headers=headers(cb)).json()['profile']['goals']=='only-b'
    assert legacy.get()['profile']['goals']=='legacy-private'
    assert 'only-b' not in api.get('/api/v1/opportunities').text


def test_session_logout_expiry_and_cookie_attributes(public_data,tmp_path):
    app,api=setup(public_data,tmp_path);r,cookie=register(app,api,'student-a')
    assert 'HttpOnly' in r.headers['set-cookie'] and 'SameSite=strict' in r.headers['set-cookie']
    assert 'Domain=' not in r.headers['set-cookie']
    assert api.get('/api/v1/auth/session',headers=headers(cookie)).json()['user']['username']=='student-a'
    assert api.request('DELETE','/api/v1/auth/session',headers=headers(cookie)).status_code==200
    assert api.get('/api/v1/personal',headers=headers(cookie)).status_code==401
    login=api.post('/api/v1/auth/session',json={'username':'STUDENT-A','password':'TestPassword_12345'},headers=headers())
    assert login.status_code==200
    cookie=login.headers['set-cookie'].split(';',1)[0]
    with app.state.account_service.connect() as db: db.execute('UPDATE sessions SET expires_at=0')
    assert api.get('/api/v1/personal',headers=headers(cookie)).status_code==401


def test_invites_single_use_invalid_registration_and_secrets_are_hashed(public_data,tmp_path):
    app,api=setup(public_data,tmp_path);invite=app.state.account_service.issue_invite()
    body={'username':'student-a','password':'TestPassword_12345','invite':invite}
    assert api.post('/api/v1/auth/register',json={**body,'invite':'wrong'},headers=headers()).status_code==422
    assert api.post('/api/v1/auth/register',json=body,headers=headers()).status_code==201
    assert api.post('/api/v1/auth/register',json={**body,'username':'student-b'},headers=headers()).status_code==422
    with app.state.account_service.connect() as db:
        dump='\n'.join(db.iterdump())
    assert body['password'] not in dump and invite not in dump
    assert api.post('/api/v1/auth/session',json={'username':'student-a','password':'wrong-password'},headers=headers()).status_code==401


def test_cross_site_writes_and_sensitive_paid_endpoints_are_rejected(public_data,tmp_path):
    app,api=setup(public_data,tmp_path);r,cookie=register(app,api,'student-a')
    for method,path,body in [('PUT','/api/v1/personal',profile()),('POST','/api/v1/favorites',{'keys':['a']}),('DELETE','/api/v1/auth/session',None)]:
        assert api.request(method,path,json=body,headers=headers(cookie,'https://attacker.invalid')).status_code==403
    assert api.get('/api/v1/personal',headers=headers(cookie,'https://attacker.invalid')).status_code==403
    for path in ['/api/v1/imports','/api/v1/updates/'+'a'*32+'/retry']:
        assert api.post(path,json={},headers=headers()).status_code==401
        assert api.post(path,json={},headers=headers(cookie)).status_code==(422 if path=='/api/v1/imports' else 403)
    assert api.get('/api/v1/favorites',headers=headers()).status_code==401
    assert api.post('/api/v1/favorites',json={'keys':['../unsafe']},headers=headers(cookie)).status_code==422
    assert api.post('/api/v1/auth/register',content='x'*9000,headers={**headers(),'content-type':'application/json'}).status_code==413


def test_rate_limit_survives_service_restart(public_data,tmp_path):
    app,api=setup(public_data,tmp_path)
    # Assert one window even if a slow CI host pauses during password hashing.
    app.state.account_service.clock=lambda:1_000_000
    # Anonymous login attempts share a server-side durable bucket, not client identity headers.
    for _ in range(10):
        response=api.post('/api/v1/auth/session',json={'username':'missing','password':'wrong-password'},headers=headers())
        assert response.status_code==401
    response=api.post('/api/v1/auth/session',json={'username':'another','password':'wrong-password'},headers=headers())
    assert response.status_code==429
    from app.accounts.service import AccountService
    reopened=AccountService(app.state.account_service.path,clock=lambda:1_000_000)
    assert not reopened.consume_attempt('login', limit=10)


def test_background_scans_all_owners_without_browser_request(public_data,tmp_path):
    app,api=setup(public_data,tmp_path);a,ca=register(app,api,'student-a');b,cb=register(app,api,'student-b')
    api.request('PUT','/api/v1/personal',json=profile(interests='机器人'),headers=headers(ca))
    api.request('PUT','/api/v1/personal',json=profile(interests='音乐'),headers=headers(cb))
    manager=app.state.account_personal_service
    for_user=manager.for_user
    a_service=for_user(a.json()['user']['id']);b_service=for_user(b.json()['user']['id'])
    docs=[{'key':'new','title':'机器人项目','text':'机器人研究','url':'https://example.edu.cn/a','href':'/updates/new'}]
    a_service.documents=lambda:docs;b_service.documents=lambda:docs
    manager.scan()
    assert a_service.get()['matches'][0]['status']=='related'
    assert b_service.get()['matches'][0]['status']=='undetermined'


def test_invite_transaction_allows_only_one_concurrent_registration(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from app.accounts.service import AccountService, AccountError
    service=AccountService(tmp_path/'accounts.sqlite3')
    invite=service.issue_invite()
    def attempt(name):
        try:return service.register(name,'ConcurrentPassword_12345',invite)['username']
        except AccountError:return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(attempt,['student-a','student-b']))
    assert sum(r is not None for r in results)==1
    assert len(service.owner_ids())==1


def test_failed_duplicate_registration_does_not_consume_invite_and_expired_invite_fails(tmp_path):
    import pytest
    from app.accounts.service import AccountService, AccountError
    now=[1000.0];service=AccountService(tmp_path/'accounts.sqlite3',clock=lambda:now[0])
    service.register('student-a','OriginalPassword_12345',service.issue_invite())
    invite=service.issue_invite(lifetime=10)
    with pytest.raises(AccountError):service.register('student-a','DuplicatePassword_12345',invite)
    service.register('student-b','AnotherPassword_12345',invite)
    expired=service.issue_invite(lifetime=1);now[0]+=2
    with pytest.raises(AccountError):service.register('student-c','AnotherPassword_12345',expired)


def test_https_cookie_and_invalid_origin_fail_closed(public_data,tmp_path):
    import pytest
    public_data.add()
    def create(origin):
        return create_app(catalog_path=public_data.catalog_path,data_root=public_data.data_root,
                          schema_path=SCHEMA_PATH,accounts_db_path=tmp_path/'accounts.sqlite3',auth_origin=origin)
    for origin in [None,'http://public.example','https://example.test/path','https://example.test@attacker.invalid/']:
        with pytest.raises(ValueError):create(origin)
    app=create('https://campus.example');api=ASGIClient(app)
    r=api.post('/api/v1/auth/register',json={'username':'student-a','password':'TestPassword_12345','invite':app.state.account_service.issue_invite()},headers=headers(origin='https://campus.example'))
    assert r.status_code==201
    assert 'Secure' in r.headers['set-cookie']
    token=r.headers['set-cookie'].split(';',1)[0].split('=',1)[1]
    with app.state.account_service.connect() as db:
        assert token not in '\n'.join(db.iterdump())
