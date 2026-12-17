import json
import pytest
from app.assistant.generator import AssistantGenerator
from app.importing.activity import ActivityGenerator
from app.model_budget import ModelBudget

def response(name,args,key='call_1'):
    return json.dumps({'role':'assistant','content':None,'tool_calls':[{'id':key,'type':'function','function':{'name':name,'arguments':json.dumps(args)}}]}).encode()

def test_plan_uses_tools_and_stops_at_pending_draft_without_confirmation(tmp_path):
    sent=[];called=[]
    replies=[response('read_selected_notices',{}),response('propose_plan',{'title':'准备参与','tasks':[{'title':'核对材料','notes':'检查通知要求'}]},'call_2')]
    def transport(request):sent.append(json.loads(request.data));return replies.pop(0)
    budget=ModelBudget(tmp_path/'budget.sqlite3')
    gen=AssistantGenerator(ActivityGenerator(api_key='synthetic-test-key',transport=transport),budget)
    context={'question':'帮我准备参与计划','notices':[{'key':'reference:a','title':'通知','text':'合成原文','href':'/opportunities/a','fingerprint':'a'*64}],'history':[],'profile':None,'facts':{},'as_of':'2026-11-30'}
    def tool(name,args):
        called.append(name)
        return {'draft_id':'d'*32} if name=='propose_plan' else {'notices':[{'text':'合成原文'}]}
    result=gen.generate_plan(context,'a'*32,tool)
    assert result['pending_action_id']=='d'*32 and called==['read_selected_notices','propose_plan']
    assert len(sent)==2 and budget.stats()['used']==2
    assert {t['function']['name'] for t in sent[0]['tools']}=={'read_selected_notices','check_conditions','propose_plan'}
    assert sent[1]['messages'][-1]['role']=='tool'

def test_unknown_tool_is_rejected_without_calling_an_action(tmp_path):
    called=[]
    gen=AssistantGenerator(ActivityGenerator(api_key='synthetic-test-key',transport=lambda _:response('confirm',{'owner_id':'other'})),ModelBudget(tmp_path/'b.sqlite3'))
    with pytest.raises(ValueError):gen.generate_plan({'question':'计划','notices':[],'facts':{}},'a'*32,lambda *a:called.append(a))
    assert not called

def test_budget_between_rounds_stops_without_replaying_first_request(tmp_path):
    budget=ModelBudget(tmp_path/'b.sqlite3',limit=1);sent=[]
    def transport(request):sent.append(1);return response('read_selected_notices',{})
    gen=AssistantGenerator(ActivityGenerator(api_key='synthetic-test-key',transport=transport),budget)
    result=gen.generate_plan({'question':'计划','notices':[],'facts':{}},'a'*32,lambda *a:{'ok':True})
    assert len(sent)==1 and result.get('pending_action_id') is None
    assert '额度' in result['paragraphs'][0]['text']

def test_account_assistant_plan_requires_separate_confirmation(public_data,tmp_path):
    from app.main import create_app
    from conftest import SCHEMA_PATH
    public_data.add()
    app=create_app(catalog_path=public_data.catalog_path,data_root=public_data.data_root,schema_path=SCHEMA_PATH,
        accounts_db_path=tmp_path/'accounts.sqlite3',auth_origin='http://127.0.0.1:3104')
    accounts=app.state.account_service;owner=accounts.register('planner','abcdef',accounts.issue_invite())['id']
    service=app.state.assistant_service
    chat=service.create(owner,['reference:synthetic_001'])
    chat=service.update(owner,chat['id'],{'facts':{'graduation_year':2027}})
    replies=[response('check_conditions',{}),response('propose_plan',{'title':'合成准备计划','tasks':[{'title':'核对材料','notes':'建议先读原通知'}]},'call_2')]
    service.generator.generator._key='synthetic-test-key'
    service.generator.generator._transport=lambda _:replies.pop(0)
    service.send(owner,chat['id'],'b'*32,'请帮我准备参与计划',expected_revision=chat['revision'],intent='plan')
    assert service.drain_once()
    turn=service.get(owner,chat['id'])['turns'][0]
    assert turn['status']=='finished',turn
    draft=app.state.action_service.draft(owner,turn['answer']['pending_action_id'])
    assert not app.state.action_service.projects(owner)
    result=app.state.action_service.confirm(owner,draft['id'],draft['revision'])
    assert len(result['tasks'])==1 and app.state.model_budget.stats()['used']==2
