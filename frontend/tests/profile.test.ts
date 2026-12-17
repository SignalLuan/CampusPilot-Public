import {test} from 'node:test';
import assert from 'node:assert/strict';
import {emptyProfile, parseSnapshot, selectMatch, uniqueMatches} from '../lib/profile-client.ts';
import {createProfileProxy} from '../lib/profile-proxy.ts';

const id='a'.repeat(32);
function match(key='collected:'+id,status='related') {
  return {key,status,title:'科研机会',primary_category:'科研升学',url:'https://example.edu.cn/a',href:'/updates/'+id,fingerprint:'b'.repeat(64),
    reasons:[{field:'interests',label:'兴趣爱好',profile_excerpt:'科研',word:'科研',location:'title',excerpt:'科研机会'}],excluded:[],unrecognized:[]};
}
function snapshot() {return {profile:emptyProfile(),version:'v1',matches:[match()],last_scan:null,error:null};}
function request(method='GET', origin='http://127.0.0.1:3102', body?:unknown) {
  return new Request('http://127.0.0.1:3102/api/personal',{method,headers:{host:'127.0.0.1:3102',origin,'content-type':'application/json'},...(body===undefined?{}:{body:JSON.stringify(body)})});
}

test('private snapshot preserves missing source selection without confusing legacy mode',()=>{
  assert.equal(parseSnapshot({...snapshot(),followed_sources_count:0}).followed_sources_count,0);
  assert.equal(parseSnapshot({...snapshot(),followed_sources_count:2}).followed_sources_count,2);
  assert.equal(parseSnapshot(snapshot()).followed_sources_count,undefined);
  for(const count of [-1,0.5,'0',1001])assert.throws(()=>parseSnapshot({...snapshot(),followed_sources_count:count}));
});

test('profile uses aspirations and interests and validates private responses',()=>{
  assert.deepEqual(Object.keys(emptyProfile()),['goals','ideas','strengths','focus','interests','needs','avoid']);
  assert.equal(parseSnapshot(snapshot()).matches[0].status,'related');
  assert.equal(parseSnapshot(snapshot()).matches[0].primary_category,'科研升学');
  assert.throws(()=>parseSnapshot({...snapshot(),matches:[{...match(),primary_category:'invalid'}]}));
  assert.throws(()=>parseSnapshot({...snapshot(),profile:{interests:5}}));
  assert.throws(()=>parseSnapshot({...snapshot(),matches:[{...match(),href:'//attacker.test'}]}));
});
test('same article aliases select consistent evidence and prefer exclusions',()=>{
  const s= parseSnapshot({...snapshot(),matches:[match(),match('reference:test','excluded')]});
  assert.equal(uniqueMatches(s.matches).length,1);
  assert.equal(uniqueMatches(s.matches)[0].status,'excluded');
  assert.equal(selectMatch(s,'missing','https://example.edu.cn/a#body')?.status,'excluded');
});
test('private proxy targets fixed loopback API and disables caching',async()=>{
  let called=false;
  const proxy=createProfileProxy('http://127.0.0.1:8002',async(input,init)=>{
    called=true;
    assert.equal(String(input),'http://127.0.0.1:8002/api/v1/personal');
    assert.equal(init?.cache,'no-store');
    assert.equal(init?.credentials,'omit');
    return Response.json(snapshot());
  });
  const response=await proxy(request('PUT',undefined,emptyProfile()));
  assert.equal(response.status,200);assert.equal(called,true);
  assert.equal(response.headers.get('cache-control'),'no-store');
});
test('private proxy rejects cross-site reads and writes without upstream requests',async()=>{
  const proxy=createProfileProxy(undefined,async()=>{throw new Error('must not fetch');});
  for(const method of ['GET','PUT','DELETE']) assert.equal((await proxy(request(method,'https://evil.test',method==='PUT'?{}:undefined))).status,403);
  const r=request();r.headers.set('sec-fetch-site','cross-site');
  assert.equal((await proxy(r)).status,403);
});
test('private proxy rejects oversized input, remote configuration and invalid responses',async()=>{
  let calls=0;
  const proxy=createProfileProxy(undefined,async()=>{calls++;return Response.json({secret:'never expose'});});
  assert.equal((await proxy(request('PUT',undefined,{...emptyProfile(),goals:'x'.repeat(131073)}))).status,413);
  assert.equal(calls,0);
  const remote=createProfileProxy('https://external.test',async()=>{throw new Error('must not fetch');});
  assert.equal((await remote(request())).status,502);
  const response=await proxy(request());
  assert.equal(response.status,502);assert.equal((await response.text()).includes('secret'),false);
});

test('private proxy accepts bounded optional academic fields in a large Chinese profile',async()=>{
  const value='学'.repeat(2000),profile={goals:value,ideas:value,strengths:value,focus:value,interests:value,needs:value,avoid:value,evaluation:{skill_level:value,weekly_hours:value,school:value,college:value,graduation_year:value,priority:'balanced'}};
  let accepted=false;const proxy=createProfileProxy(undefined,async(_input,init)=>{const submitted=JSON.parse(String(init?.body));assert.equal(submitted.evaluation.school,value);assert.equal(submitted.goals,value);accepted=true;return Response.json({...snapshot(),profile});});
  assert.equal((await proxy(request('PUT',undefined,profile))).status,200);assert.equal(accepted,true);
});
