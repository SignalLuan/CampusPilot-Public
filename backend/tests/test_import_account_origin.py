import pytest
from app.main import create_app
from app.importing.fetch import FetchError
from conftest import ASGIClient, SCHEMA_PATH

@pytest.mark.parametrize('origin', ['http://127.0.0.1:3133', 'https://campus.example'])
def test_private_import_uses_account_origin_and_preserves_shared_retry_role_boundary(public_data,tmp_path,origin):
    public_data.add()
    app=create_app(data_root=public_data.data_root,catalog_path=public_data.catalog_path,
        schema_path=SCHEMA_PATH,accounts_db_path=tmp_path/'accounts.sqlite3',auth_origin=origin,
        collection_db_path=tmp_path/'collection.sqlite3',import_root=tmp_path/'imports')
    api=ASGIClient(app);accounts=app.state.account_service
    user=accounts.register('operator','abc123',accounts.issue_invite())
    cookie='campuspilot_session='+accounts.create_session(user['id'])
    base={'origin':origin,'cookie':cookie,'host':'127.0.0.1:8000'}
    calls=[]
    def reject_url(*args,**kwargs):
        calls.append(True);raise FetchError('url_not_allowed','synthetic URL refusal; no fetch or model')
    app.state.import_service.create=reject_url
    payload={'url':'https://math.sysu.edu.cn/notice'}
    assert api.post('/api/v1/imports',json=payload,headers={**base,'origin':'https://attacker.invalid'}).status_code==403
    anonymous=api.post('/api/v1/imports',json=payload,headers={'origin':origin,'host':'127.0.0.1:8000'})
    assert anonymous.status_code==401
    member=api.post('/api/v1/imports',json=payload,headers=base)
    assert member.status_code==422 and member.json()['error']['code']=='url_not_allowed'
    assert len(calls)==1
    retry=api.post('/api/v1/updates/'+'a'*32+'/retry',json={},headers=base)
    assert retry.status_code==403 and retry.json()['error']['code']=='admin_required'
    with accounts.connect() as db:db.execute("UPDATE users SET role='admin' WHERE id=?",(user['id'],))
    allowed=api.post('/api/v1/imports',json=payload,headers=base)
    assert allowed.status_code==422 and allowed.json()['error']['code']=='url_not_allowed'
    assert len(calls)==2
    retry=api.post('/api/v1/updates/'+'a'*32+'/retry',json={},headers=base)
    assert retry.status_code==422 and retry.json()['error']['code']=='invalid_request'


def test_legacy_custom_port_proxy_server_hop_stays_valid_but_direct_browser_trust_is_not_widened(public_data,tmp_path):
    public_data.add()
    app=create_app(data_root=public_data.data_root,catalog_path=public_data.catalog_path,schema_path=SCHEMA_PATH,
        collection_db_path=tmp_path/'collection.sqlite3',import_root=tmp_path/'imports')
    api=ASGIClient(app);calls=[]
    def reject_url(*args,**kwargs):calls.append(True);raise FetchError('url_not_allowed','synthetic refusal')
    app.state.import_service.create=reject_url
    assert api.get('/api/v1/auth/session').json()=={'mode':'local','user':None}
    payload={'url':'https://math.sysu.edu.cn/notice'}
    assert api.post('/api/v1/imports',json=payload,headers={'host':'127.0.0.1:8157'}).status_code==422
    assert len(calls)==1
    assert api.post('/api/v1/imports',json=payload,headers={'host':'127.0.0.1:8157','origin':'http://127.0.0.1:3133'}).status_code==403
    assert len(calls)==1
