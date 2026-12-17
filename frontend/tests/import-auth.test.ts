import assert from 'node:assert/strict';
import test from 'node:test';
import {createImportProxy as rawImportProxy} from '../lib/import-proxy.ts';
import type {ImportFetcher} from '../lib/import-client.ts';
import {startImport} from '../lib/import-client.ts';
import {importFixture} from './import-fixture.ts';
const createImportProxy=(configured?:string,fetcher:ImportFetcher=fetch)=>rawImportProxy(configured,async(input,init)=>
  new URL(String(input)).pathname==='/api/v1/auth/session'
    ?Response.json({mode:'accounts',user:{id:'operator',username:'operator',role:'admin'}}):fetcher(input,init));

function request(){return new Request('http://127.0.0.1:3110/api/imports',{method:'POST',headers:{
  host:'127.0.0.1:3110',origin:'http://127.0.0.1:3110','content-type':'application/json',
  cookie:'analytics=private; campuspilot_session=team_session',authorization:'never-forward',
},body:JSON.stringify({url:'https://math.sysu.edu.cn/notice'})});}

test('browser import carries same-origin session credentials',async()=>{
  let credentials;
  await startImport('https://math.sysu.edu.cn/notice',undefined,async(_,options)=>{
    credentials=options?.credentials;return Response.json(importFixture(),{status:202});
  });
  assert.equal(credentials,'same-origin');
});

test('import proxy forwards only the validated origin and session cookie',async()=>{
  let headers=new Headers();
  const proxy=createImportProxy('http://127.0.0.1:8110',async(_,options)=>{
    headers=new Headers(options?.headers);return Response.json(importFixture(),{status:202});
  });
  assert.equal((await proxy.post(request())).status,202);
  assert.equal(headers.get('origin'),'http://127.0.0.1:3110');
  assert.equal(headers.get('cookie'),'campuspilot_session=team_session');
  assert.equal(headers.get('authorization'),null);
});

test('confirmed legacy mode preserves the custom-port server hop without origin or cookies',async()=>{
  const calls:string[]=[];
  const proxy=rawImportProxy(undefined,async(input,options)=>{
    const path=new URL(String(input)).pathname;calls.push(path);
    if(path==='/api/v1/auth/session')return Response.json({mode:'local',user:null});
    const headers=new Headers(options?.headers);
    assert.equal(headers.get('origin'),null);assert.equal(headers.get('cookie'),null);
    return Response.json(importFixture(),{status:202});
  });
  assert.equal((await proxy.post(request())).status,202);
  assert.deepEqual(calls,['/api/v1/auth/session','/api/v1/imports']);
});

test('unknown session mode and rejected discovery never fall back to anonymous import',async()=>{
  for(const response of [Response.json({mode:'unknown',user:null}),Response.json({error:{code:'untrusted_context'}},{status:403})]){
    let calls=0;
    const proxy=rawImportProxy(undefined,async()=>{calls++;return response;});
    assert.ok((await proxy.post(request())).status>=400);assert.equal(calls,1);
  }
});

test('public configured site cannot use the unauthenticated legacy server hop',async()=>{
  let calls=0;
  const proxy=rawImportProxy(undefined,async()=>{calls++;return Response.json({mode:'local',user:null});},'https://campus.example');
  const input=new Request('http://internal:3000/api/imports',{method:'POST',headers:{host:'campus.example',origin:'https://campus.example','content-type':'application/json'},body:JSON.stringify({url:'https://math.sysu.edu.cn/notice'})});
  assert.equal((await proxy.post(input)).status,403);assert.equal(calls,1);
});

test('import errors distinguish expired login, administrator permission and origin rejection',async()=>{
  for(const [status,code,expected] of [
    [401,'authentication_required',/登录/],
    [403,'admin_required',/管理员/],
    [403,'untrusted_context',/来源/],
  ] as const){
    const proxy=createImportProxy(undefined,async()=>Response.json({error:{code,message:'PRIVATE_PATH_AND_KEY'}},{status}));
    await assert.rejects(()=>startImport('https://math.sysu.edu.cn/notice',undefined,async()=>proxy.post(request())),error=>{
      assert.ok(error instanceof Error);assert.match(error.message,expected);
      assert.doesNotMatch(error.message,/PRIVATE_PATH_AND_KEY/);return true;
    });
  }
});

test('private report reads forward the validated session and origin',async()=>{
  let headers=new Headers();
  const proxy=createImportProxy(undefined,async(_,options)=>{
    headers=new Headers(options?.headers);return Response.json(importFixture());
  });
  const read=new Request('http://127.0.0.1:3110/api/imports/'+importFixture().id,{headers:request().headers});
  assert.equal((await proxy.get(importFixture().id,read)).status,200);
  assert.equal(headers.get('origin'),'http://127.0.0.1:3110');
  assert.equal(headers.get('cookie'),'campuspilot_session=team_session');
  assert.equal(headers.get('authorization'),null);
});
