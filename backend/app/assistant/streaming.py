"""Bounded, text-only DeepSeek stream. No retries, redirects or tool execution."""
import json,time,urllib.request
from app.importing.activity import ENDPOINT,NoRedirect,ActivityFailure,TIMEOUT

def stream_text(request):
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    started=time.monotonic();size=0;finished=False
    with opener.open(request,timeout=TIMEOUT) as response:
        while True:
            remaining=TIMEOUT-(time.monotonic()-started)
            if remaining<=0:raise TimeoutError()
            socket=getattr(getattr(getattr(response,'fp',None),'raw',None),'_sock',None)
            if socket is not None:socket.settimeout(remaining)
            line=response.readline(65537);size+=len(line)
            if len(line)>65536 or size>2*1024*1024:raise ActivityFailure('output_limit')
            if not line:break
            if not line.startswith(b'data:'):continue
            raw=line[5:].strip()
            if raw==b'[DONE]':
                if not finished:raise ActivityFailure('truncated')
                return
            value=json.loads(raw)
            choices=value.get('choices') if isinstance(value,dict) else None
            if not isinstance(choices,list) or len(choices)!=1:raise ActivityFailure('structure')
            choice=choices[0];delta=choice.get('delta',{})
            if not isinstance(delta,dict) or delta.get('tool_calls') or delta.get('function_call'):raise ActivityFailure('structure')
            if delta.get('reasoning_content') is not None and not isinstance(delta['reasoning_content'],str):raise ActivityFailure('structure')
            content=delta.get('content')
            if content is not None:
                if not isinstance(content,str):raise ActivityFailure('structure')
                if content:yield content
            reason=choice.get('finish_reason')
            if reason is not None:
                if reason!='stop':raise ActivityFailure('truncated')
                finished=True
        if not finished:raise ActivityFailure('truncated')
