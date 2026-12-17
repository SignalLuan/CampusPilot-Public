from test_accounts import setup, register, headers
from test_imported_opportunities import saved
from app.importing.models import ImportResource


def test_owned_import_assistant_materials_and_queued_question_are_private(public_data,tmp_path):
    app,api=setup(public_data,tmp_path)
    a,ca=register(app,api,'parity-a');_,cb=register(app,api,'parity-b')
    report=saved(app,a.json()['user']['id'])
    report.resources=[ImportResource(id='poster',kind='image',scope='body',url='https://www.sysu.edu.cn/poster.png',ocr_text='海报中的合成要求',read_state='text_extracted')]
    app.state.import_service._save(report)
    key='imported:'+report.id
    endpoint='/api/v1/assistant/notices?notice='+key
    result=api.get(endpoint,headers=headers(ca))
    assert result.status_code==200,result.text
    assert result.json()['items'][0]['href']=='/import?id='+report.id
    assert report.id not in api.get('/api/v1/assistant/notices',headers=headers(cb)).text
    assert api.get(endpoint,headers=headers(cb)).status_code==409
    assert api.get(endpoint,headers=headers()).status_code==401
    for cookie,state in [(ca,'available'),(cb,'unavailable')]:
        assert api.get('/api/v1/assistant/notice-status?notice='+key,headers=headers(cookie)).json()['items'][0]['state']==state
    for cookie,status in [(ca,201),(cb,409)]:
        chat=api.post('/api/v1/assistant/conversations',headers=headers(cookie),json={'notice_ids':[key]})
        assert chat.status_code==status,chat.text
        if status==201:
            question=api.post('/api/v1/assistant/conversations/'+chat.json()['id']+'/messages',headers=headers(cookie),json={'request_id':'d'*32,'text':'有哪些要求？','expected_revision':1})
            assert question.status_code==202,question.text
            assert question.json()['sources'][0]['key']==key
    document=app.state.assistant_service._documents([key],owner=a.json()['user']['id'])[0]
    assert '海报中的合成要求' in document['text']
    assert app.state.model_budget.stats()['used']==0


def test_import_actions_remain_owner_scoped_and_need_confirmation(public_data,tmp_path):
    app,api=setup(public_data,tmp_path)
    a,ca=register(app,api,'parity-plan-a');_,cb=register(app,api,'parity-plan-b')
    report=saved(app,a.json()['user']['id']);key='imported:'+report.id
    payload=dict(title='准备计划',notice_ids=[key],facts={},tasks=[dict(title='核对要求',notes='',due_date=None)])
    assert api.post('/api/v1/actions/drafts',headers=headers(cb),json=payload).status_code==409
    draft=api.post('/api/v1/actions/drafts',headers=headers(ca),json=payload)
    assert draft.status_code==201,draft.text
    assert api.get('/api/v1/actions/projects',headers=headers(ca)).json()['items']==[]
    result=api.post('/api/v1/actions/drafts/'+draft.json()['id']+'/confirm',headers=headers(ca),json={'revision':draft.json()['revision']})
    assert result.status_code==200,result.text
