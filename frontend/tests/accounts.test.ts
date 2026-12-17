import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createProfileProxy} from '../lib/profile-proxy.ts';
import {emptyProfile} from '../lib/profile-client.ts';

test('configured public site authorizes private proxy and forwards only the session cookie',async()=>{
  const proxy=createProfileProxy('http://127.0.0.1:8002',async(input,init)=>{
    assert.equal(String(input),'http://127.0.0.1:8002/api/v1/personal');
    const headers=new Headers(init?.headers);
    assert.equal(headers.get('cookie'),'campuspilot_session=abc_123');
    assert.equal(headers.get('origin'),'https://pilot.example');
    assert.equal(headers.get('authorization'),null);
    return Response.json({profile:emptyProfile(),version:null,matches:[],last_scan:null,error:null});
  },'https://pilot.example');
  const request=new Request('http://internal:3000/api/personal',{method:'PUT',headers:{host:'attacker.test',origin:'https://pilot.example',cookie:'analytics=secret; campuspilot_session=abc_123','content-type':'application/json'},body:JSON.stringify(emptyProfile())});
  assert.equal((await proxy(request)).status,200);
});
test('private proxy preserves session expiry status',async()=>{
  const proxy=createProfileProxy(undefined,async()=>Response.json({error:{code:'unauthenticated',message:'登录已失效'}},{status:401}));
  assert.equal((await proxy(new Request('http://127.0.0.1:3000/api/personal',{headers:{host:'127.0.0.1:3000'}}))).status,401);
});
test('legacy local writes accept a validated loopback Host alias at the same listener port',async()=>{
  const proxy=createProfileProxy(undefined,async()=>Response.json({profile:emptyProfile(),version:null,matches:[],last_scan:null,error:null}));
  const browser=new Request('http://localhost:3104/api/personal',{method:'PUT',headers:{host:'127.0.0.1:3104',origin:'http://127.0.0.1:3104','content-type':'application/json'},body:JSON.stringify(emptyProfile())});
  assert.equal((await proxy(browser)).status,200);
  for(const host of ['evil.test:3104','127.0.0.1:3105']){
    const hostile=new Request('http://localhost:3104/api/personal',{method:'DELETE',headers:{host,origin:'http://'+host}});assert.equal((await proxy(hostile)).status,403);
  }
});
