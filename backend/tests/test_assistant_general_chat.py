import json
import uuid

import pytest

from test_assistant import setup_assistant, question
from app.assistant.service import AssistantError


def test_general_chat_without_notices_keeps_history_and_spends_once(tmp_path):
    def reply(payload):
        return json.dumps({'paragraphs':[{'kind':'message','text':'Python 使用缩进表示代码块。','citations':[]}]}).encode()
    service,(owner,other),_,sent,budget=setup_assistant(tmp_path,transport=reply)
    chat=service.create(owner,[])
    token=uuid.uuid4().hex
    first=question(service,owner,chat,'解释 Python 缩进',request_id=token)
    assert question(service,owner,chat,'解释 Python 缩进',request_id=token)['id']==first['id']
    assert service.drain_once()
    answer=service.get(owner,chat['id'])['turns'][0]
    assert answer['status']=='finished'
    assert answer['sources']==[] and answer['answer']['paragraphs'][0]['kind']=='message'
    assert budget.stats()['used']==1
    question(service,owner,chat,'举一个例子')
    assert service.drain_once()
    context=json.loads(sent[-1]['messages'][-1]['content'])
    assert context['notices']==[] and context['history'][0]['question']=='解释 Python 缩进'
    assert service.list(other)==[]


def test_general_chat_in_material_conversation_may_use_general_knowledge(tmp_path):
    service,(owner,_),_,_,_=setup_assistant(tmp_path,transport=lambda _:json.dumps({'paragraphs':[{'kind':'message','text':'可以，我们聊聊编程。','citations':[]}]}).encode())
    chat=service.create(owner,['reference:a'])
    question(service,owner,chat,'换个话题，如何学习编程？')
    assert service.drain_once()
    assert service.get(owner,chat['id'])['turns'][0]['status']=='finished'


def test_plan_without_notices_queues_without_spending_budget(tmp_path):
    service,(owner,_),_,sent,budget=setup_assistant(tmp_path)
    service.actions=object()
    chat=service.create(owner,[])
    service.send(owner,chat['id'],uuid.uuid4().hex,'创建计划',intent='plan')
    turns=service.get(owner,chat['id'])['turns']
    assert len(turns)==1 and turns[0]['status']=='queued' and turns[0]['intent']=='plan'
    assert not sent and budget.stats()['used']==0


def test_generic_message_cannot_bypass_notice_guarantee_checks(tmp_path):
    service,(owner,_),_,_,_=setup_assistant(tmp_path,transport=lambda _:json.dumps({'paragraphs':[{'kind':'message','text':'This notice guarantees you a prize and admission.','citations':[]}]}).encode())
    chat=service.create(owner,['reference:a'])
    question(service,owner,chat,'What does this notice promise?')
    assert service.drain_once()
    assert service.get(owner,chat['id'])['turns'][0]['status']=='failed'
