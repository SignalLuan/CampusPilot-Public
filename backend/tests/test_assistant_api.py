from conftest import ASGIClient,SCHEMA_PATH
from app.main import create_app
from test_accounts import register,headers


def test_assistant_http_ownership_origin_and_no_get_side_effects(public_data,tmp_path):
    public_data.add()
    app=create_app(catalog_path=public_data.catalog_path,data_root=public_data.data_root,schema_path=SCHEMA_PATH,
        accounts_db_path=tmp_path/'accounts.sqlite3',auth_origin='http://127.0.0.1:3104')
    api=ASGIClient(app)
    assert api.get('/api/v1/assistant/conversations',headers=headers()).status_code==401
    _,a=register(app,api,'assistant-a');_,b=register(app,api,'assistant-b')
    assert api.get('/api/v1/assistant/notices',headers=headers(a)).json()['items'][0]['key']=='reference:synthetic_001'
    response=api.post('/api/v1/assistant/conversations',json={'notice_ids':['reference:synthetic_001']},headers=headers(a))
    assert response.status_code==201,response.text
    key=response.json()['id']
    assert api.get('/api/v1/assistant/conversations/'+key,headers=headers(b)).status_code==404
    assert api.get('/api/v1/assistant/conversations/'+key,headers=headers(a,origin='https://evil.test')).status_code==403
    response=api.post('/api/v1/assistant/conversations/'+key+'/messages',headers=headers(a),json={'request_id':'c'*32,'text':'What must I prepare?','expected_revision':response.json()['revision']})
    assert response.status_code==202,response.text
    for _ in range(2):
        assert api.get('/api/v1/assistant/conversations/'+key,headers=headers(a)).json()['turns'][0]['status']=='queued'
    assert app.state.model_budget.stats()['used']==0
    assert api.request('PATCH','/api/v1/assistant/conversations/'+key,headers=headers(b),json={'title':'stolen'}).status_code==404
    assert api.request('DELETE','/api/v1/assistant/conversations/'+key,headers=headers(a)).status_code==200


def test_reference_material_is_resolved_by_server_and_large_notice_is_explicit(public_data,tmp_path):
    public_data.add()
    app=create_app(catalog_path=public_data.catalog_path,data_root=public_data.data_root,schema_path=SCHEMA_PATH,
        accounts_db_path=tmp_path/'accounts.sqlite3',auth_origin='http://127.0.0.1:3104')
    service=app.state.assistant_service
    document=service.resolve('reference:synthetic_001')
    assert document['text']=='已审阅的合成公开通知正文。'
    assert document['href']=='/opportunities/synthetic_001'
    _,cookie=register(app,ASGIClient(app),'resolver-a')
    api=ASGIClient(app)
    assert api.post('/api/v1/assistant/conversations',headers=headers(cookie),json={'notice_ids':['reference:../../secret']}).status_code==409


def test_collected_material_reuses_saved_ocr_and_keeps_its_source_identity(public_data,tmp_path):
    from test_unified_reports import save
    from app.assistant.generator import AssistantGenerator
    from app.importing.models import ImportResource
    import json
    public_data.add()
    app=create_app(catalog_path=public_data.catalog_path,data_root=public_data.data_root,schema_path=SCHEMA_PATH,
        accounts_db_path=tmp_path/'accounts.sqlite3',auth_origin='http://127.0.0.1:3104')
    coordinator=app.state.report_coordinator
    row=save(coordinator.store,public_data.root,1)
    report=coordinator.submit_notice(row['id'])
    report.resources=[ImportResource(id='poster',kind='image',url='https://example.edu.cn/poster.png',scope='body',ocr_text='Poster registration deadline December 3. https://example.edu.cn/file?token=PRIVATE_SIGNED_TOKEN')]
    coordinator.imports._save(report)
    document=app.state.assistant_service.resolve('collected:'+row['id'])
    assert 'Poster registration deadline December 3.' in document['text']
    assert any(p['source_id']=='poster' for p in document['parts'])
    assert 'PRIVATE_SIGNED_TOKEN' not in str(document)
