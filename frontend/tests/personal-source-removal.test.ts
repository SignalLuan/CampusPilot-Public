import test from 'node:test';
import assert from 'node:assert/strict';
import {createFollowingProxy} from '../lib/following-proxy.ts';

const source={id:'wx-demo',name:'示例公众号',url:'https://mp.weixin.qq.com/s/demo',kind:'wechat',status:'available',note:'公开来源'};
const request=(method:string,body?:unknown)=>new Request('https://pilot.example/api/following/directory',{method,headers:{origin:'https://pilot.example','content-type':'application/json',cookie:'campuspilot_session=token'},...(body===undefined?{}:{body:JSON.stringify(body)})});
test('personal directory reads and removals use fixed session-bound endpoint',async()=>{
 const calls:{method:string;body:string|undefined}[]=[];
 const proxy=createFollowingProxy('http://127.0.0.1:8004',async(input,init)=>{
  assert.equal(String(input),'http://127.0.0.1:8004/api/v1/me/sources');
  assert.equal(new Headers(init?.headers).get('cookie'),'campuspilot_session=token');
  calls.push({method:init?.method??'GET',body:init?.body as string|undefined});
  return Response.json({sources:init?.method==='DELETE'?[]:[source],scope:'shared_public'});
 },'https://pilot.example');
 assert.equal((await proxy(request('GET'),'directory')).status,200);
 const removed=await proxy(request('DELETE',{source_id:source.id}),'directory');
 assert.equal(removed.status,200);assert.deepEqual((await removed.json()).sources,[]);
 assert.deepEqual(calls.map(c=>c.method),['GET','DELETE']);assert.deepEqual(JSON.parse(calls[1].body!),{source_id:source.id});
});
test('removal proxy rejects owner injection and preserves upstream refusal',async()=>{
 const refuse=createFollowingProxy(undefined,async()=>assert.fail('must not forward invalid deletion'),'https://pilot.example');
 for(const value of [{source_id:'wx-demo',user_id:'other'},{source_id:'../bad'},{source_ids:[]}])assert.equal((await refuse(request('DELETE',value),'directory')).status,422);
 for(const status of [401,403,404,503]){
  const proxy=createFollowingProxy(undefined,async()=>Response.json({detail:'refused'},{status}),'https://pilot.example');
  assert.equal((await proxy(request('DELETE',{source_id:'wx-demo'}),'directory')).status,status);
 }
});
