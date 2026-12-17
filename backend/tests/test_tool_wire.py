import io,json
from types import SimpleNamespace
import pytest
from app.importing.activity import _send,ActivityFailure

def test_wire_accepts_tool_calls_only_when_explicitly_enabled(monkeypatch):
    payload={'choices':[{'finish_reason':'tool_calls','message':{'role':'assistant','content':None,'tool_calls':[{'id':'call_1','type':'function','function':{'name':'check_conditions','arguments':'{}'}}]}}]}
    class Response(io.BytesIO):
        def read1(self,size):return self.read(size)
    def build(*args):return SimpleNamespace(open=lambda *a,**kw:Response(json.dumps(payload).encode()))
    monkeypatch.setattr('urllib.request.build_opener',build)
    message=json.loads(_send(object(),allow_tools=True))
    assert message['tool_calls'][0]['function']['name']=='check_conditions'
    with pytest.raises(ActivityFailure):_send(object())
