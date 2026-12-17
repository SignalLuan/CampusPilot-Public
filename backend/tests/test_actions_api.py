from conftest import ASGIClient,SCHEMA_PATH
from app.main import create_app
from test_accounts import register,headers

def test_action_routes_require_origin_owner_and_explicit_confirmation(public_data,tmp_path):
    public_data.add()
    app=create_app(catalog_path=public_data.catalog_path,data_root=public_data.data_root,schema_path=SCHEMA_PATH,
        accounts_db_path=tmp_path/'accounts.sqlite3',auth_origin='http://127.0.0.1:3104')
    api=ASGIClient(app);_,a=register(app,api,'actions-a');_,b=register(app,api,'actions-b')
    assert api.get('/api/v1/actions/projects',headers=headers()).status_code==401
    payload=dict(title='合成准备计划',notice_ids=['reference:synthetic_001'],facts={},tasks=[dict(title='核对材料',notes='',due_date=None)])
    draft=api.post('/api/v1/actions/drafts',json=payload,headers=headers(a))
    assert draft.status_code==201,draft.text
    item=draft.json();assert api.get('/api/v1/actions/projects',headers=headers(a)).json()['items']==[]
    url='/api/v1/actions/drafts/'+item['id']+'/confirm'
    assert api.post(url,json={'revision':item['revision']},headers=headers(b)).status_code==404
    assert api.post(url,json={'revision':item['revision']},headers=headers(a,origin='https://evil.test')).status_code==403
    confirmed=api.post(url,json={'revision':item['revision']},headers=headers(a))
    assert confirmed.status_code==200,confirmed.text
    assert api.post(url,json={'revision':item['revision']},headers=headers(a)).json()['id']==confirmed.json()['id']
    assert app.state.model_budget.stats()['used']==0
