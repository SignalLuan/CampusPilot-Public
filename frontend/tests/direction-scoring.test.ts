import {test} from 'node:test';
import assert from 'node:assert/strict';
import {emptyProfile,parseProfile,parseSnapshot,uniqueMatches} from '../lib/profile-client.ts';

export function rating(scores:(number|null)[]=[5,4,3,2,1,0],eligible='eligible'){
  return {version:'direction-score-v1',method:'ai',status:scores.includes(null)||eligible!=='eligible'?'partial':'complete',dimensions:['goal','growth','output','recognition','efficiency','interest'].map((id,i)=>({id,score:scores[i],reason:'原文与个人方向的比较',evidence:scores[i]===null?[]:[{location:'body',excerpt:'活动原文'}]})),total:scores.includes(null)||eligible!=='eligible'?null:62,range:{min:62,max:62},coverage:100,eligibility:{status:eligible,reason:'请核对资格',evidence:[]},advancement:{status:'pending',reason:'暂无适用官方政策',source_url:null,policy_id:null},warnings:[],evaluated_at:'2026-11-29T00:00:00Z'};
}
function match(key:string,score?:ReturnType<typeof rating>){return {key,status:'related',title:'活动',primary_category:'科研升学',url:'https://example.edu.cn/a',href:'/updates/'+'a'.repeat(32),fingerprint:'f',reasons:[],excluded:[],unrecognized:[],...(score?{rating:score}:{})};}
function snapshot(matches:unknown[]){return {profile:emptyProfile(),version:'v1',last_scan:null,error:null,matches};}

test('optional evaluation preserves legacy profiles and validates bounded preference weights',()=>{
  assert.equal(Object.keys(emptyProfile()).length,7);
  const evaluation={skill_level:'初学者',weekly_hours:'3',school:'',college:'',graduation_year:'',priority:'growth'};
  assert.deepEqual(parseProfile({...emptyProfile(),evaluation}).evaluation,{...evaluation,ai_consent:false});
  assert.deepEqual(parseProfile({...emptyProfile(),evaluation:{priority:'efficiency'}}).evaluation,{skill_level:'',weekly_hours:'',school:'',college:'',graduation_year:'',priority:'efficiency',ai_consent:false});
  for(const extra of [{priority:'wrong'},{weekly_hours:3},{school:'x'.repeat(2001)},{unknown:'x'},{weights:{goal:100,growth:0,output:0,recognition:0,efficiency:0,interest:1}},{weights:{goal:25.5,growth:24.5,output:15,recognition:15,efficiency:10,interest:10}}])assert.throws(()=>parseProfile({...emptyProfile(),evaluation:{...evaluation,...extra}}));
});

test('AI consent defaults to false and accepts only explicit boolean values',()=>{
  assert.equal(parseProfile({...emptyProfile(),evaluation:{}}).evaluation?.ai_consent,false);
  assert.equal(parseProfile({...emptyProfile(),evaluation:{ai_consent:true}}).evaluation?.ai_consent,true);
  assert.equal(parseProfile({...emptyProfile(),evaluation:{ai_consent:false}}).evaluation?.ai_consent,false);
  for(const ai_consent of [1,0,'true','false',null,{}])assert.throws(()=>parseProfile({...emptyProfile(),evaluation:{ai_consent}}));
});

test('complete DTOs reject contradictory totals, coverage and unsupported scores',()=>{
  const base=rating();for(const patch of [{range:{min:0,max:100}},{coverage:25},{dimensions:base.dimensions.map(d=>({...d,evidence:[]}))}])assert.throws(()=>parseSnapshot(snapshot([match('a',{...base,...patch})])));
});

test('snapshot retains six unknown-aware dimensions and rejects malformed scoring DTOs',()=>{
  assert.equal(parseSnapshot(snapshot([match('a',rating())])).matches[0].rating?.dimensions[0].score,5);
  assert.equal(parseSnapshot(snapshot([match('legacy')])).matches[0].rating,undefined);
  const base=rating();
  const bad=[{dimensions:base.dimensions.slice(1)},{dimensions:[...base.dimensions.slice(1),base.dimensions[1]]},{dimensions:base.dimensions.map(d=>({...d,score:3.5}))},{total:101},{coverage:-1},{range:{min:80,max:20}},{method:'rule'},{evaluated_at:'nonsense'},{warnings:['x'.repeat(2001)]},{eligibility:{...base.eligibility,status:'unknown'}},{advancement:{...base.advancement,source_url:'javascript:alert(1)'}},{dimensions:base.dimensions.map(d=>({...d,evidence:[{location:'html',excerpt:'<script>'}]}))}];
  for(const patch of bad)assert.throws(()=>parseSnapshot(snapshot([match('a',{...base,...patch} as typeof base)])));
  const partial=rating([5,null,null,null,null,null],'unknown');partial.range={min:25,max:100};partial.coverage=25;
  const parsed=parseSnapshot(snapshot([match('p',partial)])).matches[0].rating!;
  assert.equal(parsed.total,null);assert.equal(parsed.dimensions[1].score,null);
});

test('duplicate aliases choose usable ratings while exclusions always dominate',()=>{
  const full=match('full',rating()),pending=match('pending');
  assert.equal(uniqueMatches(parseSnapshot(snapshot([pending,full])).matches)[0].key,'full');
  assert.equal(uniqueMatches(parseSnapshot(snapshot([full,{...pending,status:'excluded'}])).matches)[0].status,'excluded');
  const blocked=match('blocked',rating([5,4,3,2,1,0],'ineligible'));
  assert.equal(uniqueMatches(parseSnapshot(snapshot([full,blocked])).matches)[0].rating?.eligibility.status,'ineligible');
});

test('presets change only weights, custom weights apply only in balanced, and equal totals stay stable',async()=>{
  const {weightedDirectionScore,groupDirectionItems}=await import('../lib/direction-scoring.ts');
  const a=rating([5,0,0,0,0,0]),b=rating([0,4,0,0,0,0]);
  const custom={goal:0,growth:0,output:0,recognition:0,efficiency:0,interest:100};
  const {parseDirectionRating}=await import('../lib/direction-scoring.ts');
  const score=parseDirectionRating(a);assert.equal(weightedDirectionScore(score,'balanced').total,20);assert.equal(weightedDirectionScore(score,'growth').total,20);assert.equal(weightedDirectionScore(score,'balanced',custom).total,0);assert.equal(weightedDirectionScore(score,'growth',custom).total,20);
  const matches=parseSnapshot(snapshot([match('a',a),{...match('b',b),url:'https://example.edu.cn/b'},{...match('tie',a),url:'https://example.edu.cn/tie'}])).matches;
  const s=parseSnapshot(snapshot(matches)),items=matches.map(m=>({key:m.key,source_url:m.url}));
  assert.deepEqual(groupDirectionItems(items,s,'balanced').complete.map(i=>i.key),['a','b','tie']);
  assert.deepEqual(groupDirectionItems(items,s,'growth').complete.map(i=>i.key),['b','a','tie']);
});

test('priority ranking includes partial estimates despite unknown eligibility and suppresses ineligible',async()=>{
  const scoring=await import('../lib/direction-scoring.ts').catch(()=>null);assert.ok(scoring,'direction ranking implemented');
  const a=rating([5,1,3,3,1,3]),b=rating([1,5,3,3,5,3]),partial=rating([5,null,null,null,null,null],'unknown'),blocked=rating([5,5,5,5,5,5],'ineligible');
  const matches=parseSnapshot(snapshot([match('a',a),{...match('b',b),url:'https://example.edu.cn/b'},{...match('partial',partial),url:'https://example.edu.cn/c'},{...match('blocked',blocked),url:'https://example.edu.cn/d'}])).matches;
  const items=matches.map(m=>({key:m.key,source_url:m.url}));
  const s={...parseSnapshot(snapshot(matches)),matches};
  assert.deepEqual(scoring.groupDirectionItems(items,s,'balanced').complete.map(i=>i.key),['b','a','partial']);
  assert.deepEqual(scoring.groupDirectionItems(items,s,'growth').complete.map(i=>i.key),['b','partial','a']);
  assert.deepEqual(scoring.groupDirectionItems(items,s,'balanced').pending.map(i=>i.key),[]);
  assert.equal(scoring.weightedDirectionScore(matches[2].rating!,'balanced').total,null);
  assert.deepEqual(scoring.weightedDirectionScore(matches[2].rating!,'balanced').range,{min:20,max:100});
});

test('five-point recommendation reweights known dimensions, preserves unknowns and maps legacy zero to one',async()=>{
  const scoring=await import('../lib/direction-scoring.ts');
  assert.equal(typeof scoring.recommendationScore,'function');
  const parse=scoring.parseDirectionRating;
  assert.equal(scoring.recommendationScore(parse(rating([5,3,null,null,null,null],'unknown'))),3.9);
  assert.equal(scoring.recommendationScore(parse(rating([5,3,null,null,null,null],'unknown')),'growth'),3.7);
  assert.equal(scoring.recommendationScore(parse(rating([null,null,null,null,null,null],'unknown'))),null);
  assert.equal(scoring.recommendationScore(parse(rating([null,null,null,null,2,null],'unknown'))),2);
  assert.equal(scoring.recommendationScore(parse(rating([0,null,null,null,null,null],'unknown'))),1);
  assert.equal(scoring.recommendationScore(parse(rating([5,4,3,2,1,0]))),3);
  const custom={goal:0,growth:0,output:0,recognition:0,efficiency:0,interest:100};
  const mixed=parse(rating([5,3,null,null,null,null],'unknown'));
  assert.equal(scoring.recommendationScore(mixed,'balanced',custom),null);
  assert.equal(scoring.recommendationScore(mixed,'growth',custom),3.7);
  assert.equal(scoring.recommendationScore(parse(rating([null,null,null,null,null,4],'unknown')),'balanced',custom),4);
});
