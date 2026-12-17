import assert from 'node:assert/strict';
import test from 'node:test';
import {assistantHref,noticeFromHref,toggleNotice} from '../lib/assistant-selection.ts';
import {parseConversation,parseTurn,readAssistantStream} from '../lib/assistant-client.ts';
import {createAssistantProxy} from '../lib/assistant-proxy.ts';

const chat={id:'a'.repeat(32),title:'通知比较',notice_ids:['reference:synthetic_001'],use_profile:false,revision:1,updated_at:'2026-11-29',turns:[],wait_reason:null};
test('conversation pin is explicit and optional for older records',()=>{
  assert.equal(parseConversation({...chat,pinned:true}).pinned,true);
  assert.equal(parseConversation(chat).pinned,false);
  assert.throws(()=>parseConversation({...chat,pinned:'yes'}));
});
test('live chat reads UTF8 deltas before the final answer instead of buffering',async()=>{
  const encoder=new TextEncoder(),turn={id:'b'.repeat(32),text:'你好',status:'finished',reason:null,profile_dependent:false,sources:[],created_at:'today',answer:{paragraphs:[{kind:'message',text:'你好',citations:[]}]}};
  const bytes=encoder.encode('data: '+JSON.stringify({type:'delta',text:'你'})+'\n\ndata: '+JSON.stringify({type:'delta',text:'好'})+'\n\ndata: '+JSON.stringify({type:'done',turn})+'\n\n');
  const response=new Response(new ReadableStream({start(controller){for(let i=0;i<bytes.length;i+=5)controller.enqueue(bytes.slice(i,i+5));controller.close();}}),{headers:{'content-type':'text/event-stream'}});
  const events:unknown[]=[];await readAssistantStream(response,event=>events.push(event));
  assert.deepEqual(events.slice(0,2),[{type:'delta',text:'你'},{type:'delta',text:'好'}]);
  assert.equal((events[2] as {type:string}).type,'done');
});
test('live proxy passes a stream through and validates pinning before fetching',async()=>{
  let calls=0;const proxy=createAssistantProxy('http://127.0.0.1:8000',async()=>{calls++;return new Response('data: {"type":"delta","text":"Hi"}\n\n',{headers:{'content-type':'text/event-stream'}});},'http://127.0.0.1:3000');
  const request=(method:string,body:unknown)=>new Request('http://127.0.0.1:3000/api/assistant/conversations/'+chat.id+'/stream',{method,headers:{origin:'http://127.0.0.1:3000','content-type':'application/json'},body:JSON.stringify(body)});
  const response=await proxy(request('POST',{text:'Hi',request_id:'b'.repeat(32),expected_revision:1}),['conversations',chat.id,'stream']);
  assert.equal(response.status,200);assert.ok((await response.text()).includes('"Hi"'));
  assert.equal((await proxy(request('PATCH',{pinned:'yes'}),['conversations',chat.id])).status,422);
  assert.equal(calls,1);
});
test('general chat parses ordinary answers without fabricated notice citations',()=>{
  const turn={id:'b'.repeat(32),text:'解释 Python',status:'finished',reason:null,profile_dependent:false,sources:[],created_at:'today',answer:{paragraphs:[{kind:'message',text:'使用缩进表示代码块。',citations:[]}]}};
  assert.equal(parseTurn(turn).answer!.paragraphs[0].kind,'message');
  assert.throws(()=>parseTurn({...turn,answer:{paragraphs:[{kind:'fact',text:'虚构通知要求',citations:[]}]}}));
});
test('selected notice links are local, bounded and deduplicated by original URL',()=>{
  const first=noticeFromHref('/opportunities/one','One','https://example.edu.cn/a');
  const alias=noticeFromHref('/updates/'+'b'.repeat(32),'Same','https://example.edu.cn/a');
  assert.equal(first.key,'reference:one');
  assert.equal(toggleNotice([first],alias).length,0);
  assert.equal(assistantHref([first]),'/assistant?notice=reference%3Aone');
  assert.throws(()=>noticeFromHref('https://evil.test/opportunities/a','bad'));
  assert.throws(()=>toggleNotice(Array.from({length:5},(_,i)=>noticeFromHref('/opportunities/a'+i,'A')),noticeFromHref('/opportunities/extra','extra')));
});
test('assistant DTO never accepts executable citation links or an unrelated owner payload',()=>{
  assert.equal(parseConversation(chat).use_profile,false);
  assert.throws(()=>parseConversation({...chat,id:'../private'}));
  assert.throws(()=>parseConversation({...chat,turns:[{id:'c'.repeat(32),text:'Question',status:'finished',reason:null,profile_dependent:false,sources:[],created_at:'today',answer:{paragraphs:[{kind:'fact',text:'Claim',citations:[{notice_id:'reference:one',href:'javascript:alert(1)',title:'One',fingerprint:'f',excerpt:'Quote'}]}]}}]}));
});
test('valid 400-codepoint emoji citations and response pagination remain readable',()=>{
  const value={...chat,has_more:true,next_before:10,turns:[{id:'c'.repeat(32),text:'Question',status:'finished',reason:null,profile_dependent:false,sources:[],created_at:'today',answer:{paragraphs:[{kind:'fact',text:'Known statement',citations:[{notice_id:'reference:one',href:'/opportunities/one',title:'One',fingerprint:'a'.repeat(64),excerpt:'中'.repeat(399)+'😀'}]}]}}]};
  const parsed=parseConversation(value);assert.equal(parsed.has_more,true);assert.equal([...parsed.turns![0].answer!.paragraphs[0].citations[0].excerpt].length,400);
});
test('private proxy forwards only the session cookie and bounds each action',async()=>{
  let count=0;
  const proxy=createAssistantProxy('http://127.0.0.1:8004',async(input,init)=>{
    count++;assert.equal(new URL(String(input)).pathname,'/api/v1/assistant/conversations');
    const headers=new Headers(init?.headers);assert.equal(headers.get('cookie'),'campuspilot_session=synthetic');
    assert.equal(headers.get('authorization'),null);assert.equal(init?.redirect,'error');
    assert.deepEqual(JSON.parse(String(init?.body)),{notice_ids:['reference:synthetic_001']});
    return Response.json(chat,{status:201});
  },'http://127.0.0.1:3104');
  const request=(origin='http://127.0.0.1:3104',value:unknown={notice_ids:['reference:synthetic_001']})=>new Request('http://localhost:3104/api/assistant/conversations',{method:'POST',headers:{host:'127.0.0.1:3104',origin,'content-type':'application/json',cookie:'other=private; campuspilot_session=synthetic',authorization:'must-not-forward'},body:JSON.stringify(value)});
  assert.equal((await proxy(request(),['conversations'])).status,201);
  assert.equal((await proxy(request('https://evil.test'),['conversations'])).status,403);
  assert.equal((await proxy(request(undefined,{notice_ids:[],user_id:'forged'}),['conversations'])).status,422);
  assert.equal(count,1);
});
