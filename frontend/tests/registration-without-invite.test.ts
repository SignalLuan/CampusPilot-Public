import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createAuthProxy} from '../lib/auth-proxy.ts';

const origin='https://pilot.example';
function request(data:unknown,site=origin){return new Request(origin+'/api/auth/register',{method:'POST',headers:{origin:site,'content-type':'application/json'},body:JSON.stringify(data)});}

test('registration forwards username and password without an invite and returns session cookie',async()=>{
  let calls=0;
  const proxy=createAuthProxy(undefined,async(input,init)=>{
    calls++;
    assert.equal(String(input),'http://127.0.0.1:8000/api/v1/auth/register');
    assert.deepEqual(JSON.parse(String(init?.body)),{username:'新用户',password:'abc123'});
    return Response.json({mode:'accounts',user:{id:'u1',username:'新用户',role:'member'}},{status:201,headers:{'set-cookie':'campuspilot_session=token; Path=/; HttpOnly; SameSite=Strict; Secure'}});
  },origin);
  const response=await proxy(request({username:' 新用户 ',password:'abc123'}),'register');
  assert.equal(response.status,201);
  assert.equal(calls,1);
  assert.match(response.headers.get('set-cookie')??'',/campuspilot_session=token/);
});

test('open registration still rejects invalid passwords, privilege fields and foreign origins',async()=>{
  const proxy=createAuthProxy(undefined,async()=>{assert.fail('invalid registration must not reach API');},origin);
  for(const data of [{username:'student',password:'short'},{username:' ',password:'abc123'},{username:'student',password:'abc123',role:'admin'}]){
    assert.equal((await proxy(request(data),'register')).status,422);
  }
  assert.equal((await proxy(request({username:'student',password:'abc123'},'https://evil.invalid'),'register')).status,403);
});
