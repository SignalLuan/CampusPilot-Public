import {test} from 'node:test';
import assert from 'node:assert/strict';
import {parseSession} from '../lib/auth-client.ts';
const source={id:'campus_news',name:'校园公告',url:'https://www.sysu.edu.cn/',kind:'website',status:'available',note:'共享公开来源'} as const;
const pending={id:'r1',name:'新来源',url:'',note:'',status:'pending',source_id:null,candidate:null,message:'等待核验',created_at:'2026-11-28T10:00:00Z'};
const request=(method='GET',body?:unknown,origin='https://pilot.example')=>new Request('https://pilot.example/api/following/requests',{method,headers:{origin,host:'pilot.example',cookie:'unrelated=hidden; campuspilot_session=token123','content-type':'application/json'},...(body===undefined?{}:{body:JSON.stringify(body)})});
test('session preserves explicit admin role and rejects invalid role without weakening older session parsing',()=>{
  assert.equal(parseSession({mode:'accounts',user:{id:'u1',username:'中',role:'admin'}}).user?.role,'admin');
  assert.throws(()=>parseSession({mode:'accounts',user:{id:'u1',username:'中',role:'owner'}}));
  assert.deepEqual(parseSession({mode:'accounts',user:{id:'u1',username:'中'}}),{mode:'accounts',user:{id:'u1',username:'中'}});
});
test('source parsers preserve pending vs confirmed mapping and reject unsafe candidates',async()=>{
  const mod=await import('../lib/following-client.ts').catch(()=>null);assert.ok(mod,'source parsers implemented');
  assert.deepEqual(mod.parseSourceDirectory({sources:[source],scope:'shared_public'}).sources,[source]);
  assert.deepEqual(mod.parseSourceRequests({requests:[pending]}),[pending]);
  const awaiting={...pending,status:'awaiting_confirmation',source_id:'campus_news',candidate:source};
  assert.equal(mod.parseSourceRequests({requests:[awaiting]})[0].candidate?.name,'校园公告');
  assert.throws(()=>mod.parseSourceRequests({requests:[{...awaiting,candidate:{...source,url:'javascript:alert(1)'}}]}));
  assert.throws(()=>mod.parseSourceRequests({requests:[{...awaiting,source_id:'different'}]}));
  assert.deepEqual(mod.parseFollows({source_ids:[],version:'v0'}),{source_ids:[],version:'v0'});
});
test('following proxy whitelists paths, carries only session cookie, and never fetches submitted source URLs',async()=>{
  const mod=await import('../lib/following-proxy.ts').catch(()=>null);assert.ok(mod,'following proxy implemented');
  const proxy=mod.createFollowingProxy('http://127.0.0.1:8004',async(input,init)=>{
    assert.equal(String(input),'http://127.0.0.1:8004/api/v1/me/source-requests');assert.equal(new Headers(init?.headers).get('cookie'),'campuspilot_session=token123');
    assert.equal(new Headers(init?.headers).get('origin'),'https://pilot.example');assert.equal(init?.cache,'no-store');
    assert.deepEqual(JSON.parse(String(init?.body)),{name:'',url:'https://mp.weixin.qq.com/s/public',note:''});
    return Response.json({requests:[pending]}, {status:201});
  },'https://pilot.example');
  const result=await proxy(request('POST',{name:'',url:'https://mp.weixin.qq.com/s/public',note:''}),'requests');
  assert.equal(result.status,201);assert.equal(result.headers.get('cache-control'),'no-store');
  const rejected=mod.createFollowingProxy(undefined,async()=>assert.fail('must not fetch'),'https://pilot.example');
  assert.equal((await rejected(request(),'../../personal')).status,404);
  assert.equal((await rejected(request('POST',{},'https://evil.test'),'requests')).status,403);
  assert.equal((await rejected(request('POST',{name:'x',url:'http://127.0.0.1/internal',note:''}),'requests')).status,422);
  assert.equal((await rejected(request('POST',{name:'x',url:'',note:'x'.repeat(9000)}),'requests')).status,413);
});
test('following proxy separates personal writes and admin candidate review and retains auth refusals',async()=>{
  const mod=await import('../lib/following-proxy.ts').catch(()=>null);assert.ok(mod,'following proxy implemented');
  const paths:string[]=[];
  const proxy=mod.createFollowingProxy(undefined,async(input)=>{paths.push(String(input));return Response.json({requests:[pending]});},'https://pilot.example');
  assert.equal((await proxy(request('PUT',{request_id:'r1',status:'awaiting_confirmation',source_id:'campus_news',message:'请确认对应关系'}),'review')).status,200);
  assert.equal(paths[0],'http://127.0.0.1:8000/api/v1/admin/source-requests');
  assert.equal((await proxy(request('POST',{request_id:'r1',source_id:'campus_news'}),'confirm')).status,200);
  assert.equal(paths[1],'http://127.0.0.1:8000/api/v1/me/source-requests/confirm');
  for(const status of [401,403,422,429]){
    const denied=mod.createFollowingProxy(undefined,async()=>Response.json({error:{code:'denied',message:'secret'}},{status}),'https://pilot.example');
    assert.equal((await denied(request(),'review')).status,status);
  }
  assert.equal((await proxy(request('PUT',{request_id:'r1',status:'awaiting_confirmation',source_id:null,message:''}),'review')).status,422);
  assert.equal((await proxy(request('PUT',{source_ids:['bad/id']}),'follows')).status,422);
});
test('review submission clears a prior candidate when the outcome is limited or unavailable',async()=>{
  const mod=await import('../lib/following-client.ts');
  assert.equal(typeof mod.buildReviewDecision,'function','review decision payload builder implemented');
  assert.deepEqual(mod.buildReviewDecision('r1','limited','campus_news','暂时受限'),{request_id:'r1',status:'limited',source_id:null,message:'暂时受限'});
  assert.deepEqual(mod.buildReviewDecision('r1','unavailable','campus_news','无法接入'),{request_id:'r1',status:'unavailable',source_id:null,message:'无法接入'});
  assert.deepEqual(mod.buildReviewDecision('r1','awaiting_confirmation','campus_news','请确认'),{request_id:'r1',status:'awaiting_confirmation',source_id:'campus_news',message:'请确认'});
});
test('source confirmation binds the candidate shown and reports changed candidate conflicts clearly',async()=>{
  const mod=await import('../lib/following-client.ts');
  assert.throws(()=>mod.validateFollowingBody('confirm',{request_id:'r1'}));
  assert.deepEqual(JSON.parse(mod.validateFollowingBody('confirm',{request_id:'r1',source_id:'campus_news'})),{request_id:'r1',source_id:'campus_news'});
  assert.equal(typeof mod.followingFailureMessage,'function');
  assert.equal(mod.followingFailureMessage(409),'候选来源已更新，请重新读取后确认');
});
test('source search matches trimmed case-insensitive names ids URLs and kinds without mutating source selection',async()=>{
  const mod=await import('../lib/following-client.ts');assert.equal(typeof mod.filterSources,'function');
  const values=[source,{...source,id:'wechat_math',name:'数学公众号',url:'https://mp.weixin.qq.com/s/math',kind:'wechat' as const}];
  assert.deepEqual(mod.filterSources(values,'  SYSU.EDU  ').map(s=>s.id),['campus_news']);
  assert.deepEqual(mod.filterSources(values,'WECHAT').map(s=>s.id),['wechat_math']);
  assert.deepEqual(mod.filterSources(values,'公众号').map(s=>s.id),['wechat_math']);
  assert.deepEqual(mod.filterSources(values,'campus_NEWS').map(s=>s.id),['campus_news']);
  assert.deepEqual(mod.filterSources(values,'数学').map(s=>s.id),['wechat_math']);assert.equal(mod.filterSources(values,'  ').length,2);
});
test('verification metadata parses independently from collection and rejects unsafe evidence',async()=>{
  const mod=await import('../lib/following-client.ts');
  const verification={state:'checking',checked_at:null,message:'正在核验',evidence:[],attempts:1};
  const item=mod.parseSourceRequests({requests:[{...pending,verification,collection_state:'not_started'}]})[0];
  assert.deepEqual(item.verification,verification);assert.equal(item.collection_state,'not_started');
  assert.throws(()=>mod.parseSourceRequests({requests:[{...pending,verification:{...verification,state:'connected'}}]}));
  assert.throws(()=>mod.parseSourceRequests({requests:[{...pending,verification:{...verification,evidence:[{url:'http://127.0.0.1/private',title:'bad'}]}}]}));
  assert.throws(()=>mod.parseSourceRequests({requests:[{...pending,collection_state:'collecting'}]}));
});
test('owner recheck proxy uses fixed endpoint and allows request id only',async()=>{
  const {createFollowingProxy}=await import('../lib/following-proxy.ts');
  const proxy=createFollowingProxy(undefined,async(input,init)=>{assert.equal(String(input),'http://127.0.0.1:8000/api/v1/me/source-requests/recheck');assert.deepEqual(JSON.parse(String(init?.body)),{request_id:'r1'});return Response.json({requests:[pending]});},'https://pilot.example');
  assert.equal((await proxy(request('POST',{request_id:'r1'}),'recheck')).status,200);
  assert.equal((await proxy(request('POST',{request_id:'r1',url:'https://evil.com'}),'recheck')).status,422);
});

test('new source approval uses administrator endpoint and preserves registration and collection results',async()=>{
  const {createFollowingProxy}=await import('../lib/following-proxy.ts');
  const {parseSourceRequests}=await import('../lib/following-client.ts');
  const proxy=createFollowingProxy(undefined,async(input,init)=>{
    assert.equal(String(input),'http://127.0.0.1:8000/api/v1/admin/source-requests/approve');
    assert.deepEqual(JSON.parse(String(init?.body)),{request_id:'r1'});
    return Response.json({requests:[{...pending,registration_ready:true,collection_state:'queued'}]});
  },'https://pilot.example');
  const result=await proxy(request('POST',{request_id:'r1'}),'approve');
  assert.equal(result.status,200);
  const parsed=parseSourceRequests(await result.json())[0];
  assert.equal(parsed.registration_ready,true);assert.equal(parsed.collection_state,'queued');
  assert.throws(()=>parseSourceRequests({requests:[{...pending,registration_ready:'yes'}]}));
});

test('single source input accepts a WeChat article and derives the account without a supplied name',async()=>{
  const mod=await import('../lib/following-client.ts');
  assert.equal(typeof mod.sourceRequestFromInput,'function');
  assert.deepEqual(mod.sourceRequestFromInput(' https://mp.weixin.qq.com/s/public ','note'),{name:'',url:'https://mp.weixin.qq.com/s/public',note:'note'});
  assert.throws(()=>mod.sourceRequestFromInput(' 深圳教育 ',''),/公众号文章链接/);
  assert.throws(()=>mod.sourceRequestFromInput(' ',''));
  assert.throws(()=>mod.sourceRequestFromInput('http://example.org/',''));
  assert.doesNotThrow(()=>mod.validateFollowingBody('requests',{name:'',url:'https://mp.weixin.qq.com/s/public',note:''}));
  assert.throws(()=>mod.validateFollowingBody('requests',{name:'',url:'',note:''}));
});
