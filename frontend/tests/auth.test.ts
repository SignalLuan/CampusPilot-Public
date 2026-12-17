import {test} from 'node:test';
import assert from 'node:assert/strict';
const session=()=>({mode:'accounts',user:{id:'u1',username:'student'}});
const request=(method='GET',origin='https://pilot.example',body?:unknown)=>new Request('https://pilot.example/api/auth/session',{method,headers:{origin,cookie:'other=hidden; campuspilot_session=token123','content-type':'application/json'},...(body===undefined?{}:{body:JSON.stringify(body)})});
test('Chinese, short and symbolic names pass registration and session parsing with six character passwords',async()=>{
  const {createAuthProxy}=await import('../lib/auth-proxy.ts');
  const {parseSession}=await import('../lib/auth-client.ts');
  for(const name of ['中','x','小 明🌟!','<name>']){
    const value={mode:'accounts',user:{id:'u1',username:name}};
    const proxy=createAuthProxy(undefined,async()=>Response.json(value,{status:201}),'https://pilot.example');
    const result=await proxy(request('POST',undefined,{username:name,password:'abc123',invite:'test-invite'}),'register');
    assert.equal(result.status,201);
    assert.equal(parseSession(await result.json()).user?.username,name);
  }
  const proxy=createAuthProxy(undefined,async()=>Response.json(session()),'https://pilot.example');
  for(const value of [{username:'中',password:'12345',invite:'test'},{username:' ',password:'abc123',invite:'test'},{username:'bad\nname',password:'abc123',invite:'test'}]){
    assert.equal((await proxy(request('POST',undefined,value),'register')).status,422);
  }
});
test('session parser distinguishes local and accounts mode and rejects malformed identities',async()=>{
  const mod=await import('../lib/auth-client.ts').catch(()=>null);assert.ok(mod,'auth parser is implemented');
  assert.deepEqual(mod.parseSession({mode:'local',user:null}),{mode:'local',user:null});
  assert.deepEqual(mod.parseSession(session()),session());
  assert.throws(()=>mod.parseSession({mode:'local',user:session().user}));
  assert.throws(()=>mod.parseSession({mode:'accounts',user:{id:'u1',username:'   '}}));
});
test('auth proxy forwards session cookie, safe origin and named Set-Cookie only',async()=>{
  const mod=await import('../lib/auth-proxy.ts').catch(()=>null);assert.ok(mod,'auth proxy is implemented');
  const proxy=mod.createAuthProxy('http://127.0.0.1:8000',async(input,init)=>{
    assert.equal(String(input),'http://127.0.0.1:8000/api/v1/auth/session');
    assert.equal(new Headers(init?.headers).get('cookie'),'campuspilot_session=token123');
    assert.equal(new Headers(init?.headers).get('origin'),'https://pilot.example');
    return Response.json(session(),{headers:{'Set-Cookie':'campuspilot_session=newtoken; Path=/; HttpOnly; SameSite=Strict; Secure'}});
  },'https://pilot.example');
  const result=await proxy(request('POST',undefined,{username:'student',password:'long enough password'}),'session');
  assert.equal(result.status,200);assert.match(result.headers.get('set-cookie')??'',/^campuspilot_session=newtoken/);assert.equal(result.headers.get('cache-control'),'no-store');
});
test('auth proxy rejects foreign origins, unsafe actions, oversized requests and invalid success payloads',async()=>{
  const mod=await import('../lib/auth-proxy.ts').catch(()=>null);assert.ok(mod,'auth proxy is implemented');
  let calls=0;const proxy=mod.createAuthProxy(undefined,async()=>{calls++;return Response.json({secret:'private'});},'https://pilot.example');
  assert.equal((await proxy(request('POST','https://evil.test',{}),'session')).status,403);
  assert.equal((await proxy(request(),'../personal')).status,404);
  assert.equal((await proxy(request('POST',undefined,{username:'student',password:'x'.repeat(20000)}),'session')).status,413);
  assert.equal(calls,0);assert.equal((await proxy(request(),'session')).status,502);
});
test('favorites validates server ids and forwards authenticated group toggle',async()=>{
  const mod=await import('../lib/favorites-proxy.ts').catch(()=>null);assert.ok(mod,'favorites proxy is implemented');
  const proxy=mod.createFavoritesProxy(undefined,async(input,init)=>{
    assert.equal(String(input),'http://127.0.0.1:8000/api/v1/favorites');assert.deepEqual(JSON.parse(String(init?.body)),{keys:['notice_a','sample-b']});
    return Response.json({ids:['notice_a','sample-b']});
  },'https://pilot.example');
  assert.deepEqual(await (await proxy(request('POST',undefined,{keys:['notice_a','sample-b']}))).json(),{ids:['notice_a','sample-b']});
  const invalid=mod.createFavoritesProxy(undefined,async()=>Response.json({ids:['<script>']}),'https://pilot.example');assert.equal((await invalid(request())).status,502);
});
test('logout forwards the framework quoted empty session cookie to clear browser login',async()=>{
  const {createAuthProxy}=await import('../lib/auth-proxy.ts');
  const proxy=createAuthProxy(undefined,async()=>Response.json({mode:'accounts',user:null},{headers:{'Set-Cookie':'campuspilot_session=""; expires=Sat, 28 Nov 2026 10:00:00 GMT; HttpOnly; Max-Age=0; Path=/; SameSite=strict; Secure'}}),'https://pilot.example');
  const result=await proxy(request('DELETE'),'session');
  assert.match(result.headers.get('set-cookie')??'',/campuspilot_session=""/);
});
test('configured private routes never accept foreign Origin through forwarded host headers',async()=>{
  const {createAuthProxy}=await import('../lib/auth-proxy.ts');
  const proxy=createAuthProxy(undefined,async()=>{assert.fail('no upstream access');},'https://pilot.example');
  const foreign=request('POST','https://evil.test',{});foreign.headers.set('x-forwarded-host','pilot.example');foreign.headers.set('x-forwarded-proto','https');
  assert.equal((await proxy(foreign,'session')).status,403);
  const absent=new Request('https://evil.test/api/auth/session',{headers:{host:'evil.test','x-forwarded-host':'pilot.example'}});
  assert.equal((await proxy(absent,'session')).status,403);
});
test('auth proxy preserves actionable refusal status and rejects oversized upstream payloads',async()=>{
  const {createAuthProxy}=await import('../lib/auth-proxy.ts');
  for(const status of [401,403,422,429]){
    const proxy=createAuthProxy(undefined,async()=>Response.json({error:{code:'private',message:'private backend detail'}},{status}),'https://pilot.example');
    const result=await proxy(request(),'session');assert.equal(result.status,status);assert.equal((await result.text()).includes('backend detail'),false);
  }
  const proxy=createAuthProxy(undefined,async()=>Response.json({mode:'accounts',user:{id:'u1',username:'x'.repeat(9000)}}),'https://pilot.example');
  assert.equal((await proxy(request(),'session')).status,502);
});
test('same-origin browser read uses configured actual Host when Next normalizes the internal URL',async()=>{
  const {createAuthProxy}=await import('../lib/auth-proxy.ts');
  const proxy=createAuthProxy(undefined,async()=>Response.json({mode:'accounts',user:null}),'http://127.0.0.1:3104');
  const browser=new Request('http://localhost:3104/api/auth/session',{headers:{host:'127.0.0.1:3104','sec-fetch-site':'same-origin'}});
  assert.equal((await proxy(browser,'session')).status,200);
  for(const host of ['evil.test:3104','127.0.0.1:3105']){
    const hostile=new Request('http://localhost:3104/api/auth/session',{headers:{host,'x-forwarded-host':'127.0.0.1:3104','sec-fetch-site':'same-origin'}});
    assert.equal((await proxy(hostile,'session')).status,403);
  }
});
