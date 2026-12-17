import {test} from 'node:test';
import assert from 'node:assert/strict';
import {parseSession} from '../lib/auth-client.ts';
import {createAuthProxy} from '../lib/auth-proxy.ts';

const user={id:'u1',username:'student',role:'member',nickname:'小舟🌟',avatar_version:'a'.repeat(64)};
const session={mode:'accounts',user};
function request(action:string,method='GET',body?:unknown,origin='https://pilot.example'){
  return new Request('https://pilot.example/api/auth/'+action,{method,headers:{origin,cookie:'other=hidden; campuspilot_session=abc','content-type':'application/json'},...(body===undefined?{}:{body:JSON.stringify(body)})});
}
test('session keeps display identity without replacing login identity',()=>{
  assert.deepEqual(parseSession(session),session);
  assert.throws(()=>parseSession({...session,user:{...user,nickname:'a'.repeat(25)}}));
  assert.throws(()=>parseSession({...session,user:{...user,avatar_version:'https://evil.test'}}));
});
test('profile save preserves safe identity and forwards current session only',async()=>{
  const proxy=createAuthProxy(undefined,async(input,init)=>{
    assert.equal(String(input),'http://127.0.0.1:8000/api/v1/auth/profile');
    assert.equal(new Headers(init?.headers).get('cookie'),'campuspilot_session=abc');
    assert.deepEqual(JSON.parse(String(init?.body)),{nickname:'小舟🌟',avatar:null});
    return Response.json(session);
  },'https://pilot.example');
  const response=await proxy(request('profile','POST',{nickname:'小舟🌟',avatar:null}),'profile');
  assert.equal(response.status,200);assert.deepEqual(await response.json(),session);
  assert.equal(response.headers.get('cache-control'),'no-store');
});
test('profile rejects foreign origin and extra owner fields before upstream access',async()=>{
  const proxy=createAuthProxy(undefined,async()=>{assert.fail('upstream must not be accessed');},'https://pilot.example');
  assert.equal((await proxy(request('profile','POST',{nickname:'a'},'https://evil.test'),'profile')).status,403);
  assert.equal((await proxy(request('profile','POST',{nickname:'a',owner_id:'u2'}),'profile')).status,422);
  assert.equal((await proxy(request('profile','POST',{nickname:'a',avatar:'https://evil.test'}),'profile')).status,422);
  assert.equal((await proxy(request('profile'),'profile')).status,405);
});
test('avatar proxy returns bounded private PNG and refuses other content types',async()=>{
  const png=Uint8Array.from([137,80,78,71,13,10,26,10,0]);
  const proxy=createAuthProxy(undefined,async()=>new Response(png,{headers:{'content-type':'image/png'}}),'https://pilot.example');
  const response=await proxy(request('avatar'),'avatar');
  assert.equal(response.status,200);assert.equal(response.headers.get('content-type'),'image/png');
  assert.equal(response.headers.get('cache-control'),'no-store');assert.equal(response.headers.get('vary'),'Cookie');
  assert.deepEqual(new Uint8Array(await response.arrayBuffer()),png);
  for(const result of [new Response('<svg/>',{headers:{'content-type':'image/svg+xml'}}),new Response(new Uint8Array(300000),{headers:{'content-type':'image/png'}})]){
    const bad=createAuthProxy(undefined,async()=>result,'https://pilot.example');
    assert.equal((await bad(request('avatar'),'avatar')).status,502);
  }
});
