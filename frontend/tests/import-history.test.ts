import assert from 'node:assert/strict';
import test from 'node:test';
import {createImportProxy} from '../lib/import-proxy.ts';

const origin='http://127.0.0.1:3000';
const item=()=>({id:'a'.repeat(32),source_url:'https://math.sysu.edu.cn/notice',title:'公开通知',status:'running',activity_status:null,created_at:'2026-12-01T01:00:00Z',updated_at:'2026-12-01T01:01:00Z'});
const page=()=>({items:[item()],total:1,offset:0,limit:20});
const request=(query='')=>new Request(origin+'/api/imports'+query,{headers:{host:'127.0.0.1:3000',origin,cookie:'other=hidden; campuspilot_session=abc',authorization:'not-forwarded'}});

test('history parser validates bounded summaries and keeps only known fields',async()=>{
  const mod=await import('../lib/import-history.ts').catch(()=>null);
  assert.ok(mod,'import history module is implemented');
  assert.deepEqual(mod.parseImportHistory(page()),page());
  for(const value of [{...page(),items:[{...item(),id:'../bad'}]},{...page(),total:-1},{...page(),limit:100},{...page(),items:[{...item(),source_url:'javascript:alert(1)'}]},{...page(),items:[{...item(),activity_status:'invented'}]}])assert.throws(()=>mod.parseImportHistory(value));
});

test('last report is remembered by account and refuses malformed or blocked storage',async()=>{
  const mod=await import('../lib/import-history.ts').catch(()=>null);assert.ok(mod);
  const values=new Map<string,string>();
  const storage={getItem:(key:string)=>values.get(key)??null,setItem:(key:string,value:string)=>{values.set(key,value);}};
  mod.saveImportSelection(storage,'user-a','a'.repeat(32));
  assert.equal(mod.readImportSelection(storage,'user-a'),'a'.repeat(32));
  assert.equal(mod.readImportSelection(storage,'user-b'),null);
  assert.equal(mod.readImportSelection(storage,'anonymous'),null);
  const blocked={getItem(){throw new Error();},setItem(){throw new Error();}};
  assert.equal(mod.readImportSelection(blocked,'user-a'),null);
  assert.equal(mod.saveImportSelection(blocked,'user-a','a'.repeat(32)),false);
  assert.equal(mod.saveImportSelection(storage,'user-a','../bad'),false);
  assert.equal(mod.readImportSelection(storage,'user-a'),'a'.repeat(32));
});

test('history proxy validates account context and strips private response fields',async()=>{
  let calls=0;
  const proxy=createImportProxy(undefined,async(input,init)=>{
    calls++;
    const headers=new Headers(init?.headers);
    assert.equal(headers.get('origin'),origin);
    assert.equal(headers.get('cookie'),'campuspilot_session=abc');
    assert.equal(headers.get('authorization'),null);
    if(new URL(String(input)).pathname==='/api/v1/auth/session')return Response.json({mode:'accounts',user:{id:'user-a',username:'a'}});
    assert.equal(new URL(String(input)).pathname,'/api/v1/imports');
    return Response.json({...page(),secret:'hidden',items:[{...item(),owner_id:'private-user',body:'private-body'}]});
  },origin);
  assert.equal(typeof proxy.list,'function','history proxy list is implemented');
  const response=await proxy.list(request());
  assert.equal(response.status,200);assert.deepEqual(await response.json(),page());
  assert.equal(response.headers.get('cache-control'),'no-store');assert.ok(calls>0);
});

test('history cannot forge account or bypass origin and retains login refusal',async()=>{
  let calls=0;const proxy=createImportProxy(undefined,async()=>{calls++;return Response.json({error:{code:'authentication_required'}},{status:401});},origin);
  assert.equal(typeof proxy.list,'function');
  assert.equal((await proxy.list(request('?owner_id=other'))).status,400);
  assert.equal((await proxy.list(request('?offset=-1'))).status,400);
  assert.equal((await proxy.list(request('?limit=51'))).status,400);
  const foreign=request();foreign.headers.set('origin','https://evil.invalid');
  assert.equal((await proxy.list(foreign)).status,403);assert.equal(calls,0);
  assert.equal((await proxy.list(request())).status,401);
});

test('history legacy local mode retains validated server-only hop for custom ports',async()=>{
  const localOrigin='http://127.0.0.1:3121';
  const proxy=createImportProxy(undefined,async(input,init)=>{
    if(new URL(String(input)).pathname==='/api/v1/auth/session')return Response.json({mode:'local',user:null});
    const headers=new Headers(init?.headers);assert.equal(headers.get('cookie'),null);assert.equal(headers.get('origin'),null);
    return Response.json(page());
  },localOrigin);
  assert.equal(typeof proxy.list,'function');
  assert.equal((await proxy.list(new Request(localOrigin+'/api/imports',{headers:{host:'127.0.0.1:3121'}}))).status,200);
});
