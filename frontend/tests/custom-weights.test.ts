import test from 'node:test';
import assert from 'node:assert/strict';
import * as scoring from '../lib/direction-scoring.ts';
import {emptyProfile,type ProfileSnapshot} from '../lib/profile-client.ts';

test('sliders preserve the selected percentage and redistribute the other integer weights to exactly 100',()=>{
  assert.equal(typeof scoring.adjustDirectionWeight,'function');
  const weights=scoring.PRIORITY_WEIGHTS.balanced;
  for(const id of scoring.DIMENSION_IDS)for(let percent=0;percent<=100;percent++){
    const result=scoring.adjustDirectionWeight(weights,id,percent);
    assert.equal(result[id],percent);
    assert.equal(Object.values(result).reduce((a,b)=>a+b,0),100);
    assert.ok(Object.values(result).every(v=>Number.isInteger(v)&&v>=0&&v<=100));
  }
  assert.deepEqual(weights,scoring.PRIORITY_WEIGHTS.balanced);
  const single={goal:100,growth:0,output:0,recognition:0,efficiency:0,interest:0};
  assert.deepEqual(scoring.adjustDirectionWeight(single,'goal',0),{goal:0,growth:20,output:20,recognition:20,efficiency:20,interest:20});
  assert.deepEqual(scoring.adjustDirectionWeight(weights,'goal',weights.goal),weights);
});

test('custom selection reuses the active preset and persists through the existing evaluation contract',()=>{
  assert.equal(typeof scoring.selectDirectionMode,'function');
  const value={...scoring.defaultEvaluation(),priority:'growth' as const,ai_consent:true};
  const custom=scoring.selectDirectionMode(value,'custom');
  assert.equal(scoring.directionMode(custom),'custom');
  assert.equal(custom.priority,'balanced');
  assert.deepEqual(custom.weights,scoring.PRIORITY_WEIGHTS.growth);
  assert.deepEqual(scoring.parseEvaluation(custom),custom);
  assert.equal(custom.ai_consent,true);
  const balanced=scoring.selectDirectionMode(custom,'balanced');
  assert.equal(scoring.directionMode(balanced),'balanced');
  assert.equal(balanced.weights,undefined);
});

test('draft custom weights update both card scores and ranking without changing cached dimensions',()=>{
  const a=scoring.basicRating(null,{title:'Python训练营'}),b=structuredClone(a);
  a.dimensions.forEach(d=>{d.score=d.id==='goal'?5:1;});
  b.dimensions.forEach(d=>{d.score=d.id==='growth'?5:1;});
  const weights={goal:100,growth:0,output:0,recognition:0,efficiency:0,interest:0};
  const snapshot:ProfileSnapshot={profile:emptyProfile(),version:'v',last_scan:null,error:null,matches:[a,b].map((rating,i)=>({key:String(i),title:'活动',primary_category:'unknown',url:`https://example.edu.cn/${i}`,href:'/updates/'+'a'.repeat(32),fingerprint:'f',status:'related',reasons:[],excluded:[],unrecognized:[],rating}))};
  const items=snapshot.matches.map(m=>({key:m.key,source_url:m.url}));
  const before=JSON.stringify(snapshot);
  assert.equal(scoring.recommendationScore(a,'balanced',weights),5);
  assert.deepEqual(scoring.groupDirectionItems(items,snapshot,'balanced',weights).complete.map(x=>x.key),['0','1']);
  assert.deepEqual(scoring.groupDirectionItems(items,snapshot,'balanced',{...weights,goal:0,growth:100}).complete.map(x=>x.key),['1','0']);
  assert.equal(JSON.stringify(snapshot),before);
});
