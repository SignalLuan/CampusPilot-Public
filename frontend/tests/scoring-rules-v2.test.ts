import test from 'node:test';
import assert from 'node:assert/strict';
import {PRIORITY_WEIGHTS,parseDirectionRating,recommendationScore,weightedDirectionScore,basicRating,type DirectionRating} from '../lib/direction-scoring.ts';
function raw(){return {version:'direction-score-v1',rules_version:'direction-rules-v2',method:'ai',status:'partial',dimensions:['goal','growth','output','recognition','efficiency','interest'].map(id=>({id,score:4,assessment:'scored',confidence:'medium',missing:[],reason:'原文支持',evidence:[{location:'body',excerpt:'真实活动任务'}]})),total:null,range:{min:0,max:100},coverage:100,eligibility:{status:'unknown',reason:'待核实',evidence:[]},advancement:{status:'pending',reason:'待核实',source_url:null,policy_id:null},facts:[],warnings:[],evaluated_at:'2026-12-02T00:00:00Z'};}
test('four modes share the requested weights',()=>{
  assert.deepEqual(PRIORITY_WEIGHTS.balanced,{goal:20,growth:25,output:15,recognition:10,efficiency:20,interest:10});
  assert.equal(PRIORITY_WEIGHTS.growth.growth,35);assert.equal(PRIORITY_WEIGHTS.efficiency.recognition,5);
});
test('unknown weight stays pending while explicit inapplicable weight is excluded',()=>{
  const value=raw();Object.assign(value.dimensions[3],{score:null,assessment:'unknown',confidence:'low'});
  const pending=parseDirectionRating(value);assert.equal(recommendationScore(pending),3.7);
  Object.assign(value.dimensions[3],{assessment:'not_applicable'});
  const excluded=parseDirectionRating(value);assert.equal(recommendationScore(excluded),3.7);
  assert.deepEqual(weightedDirectionScore(excluded).range,{min:80,max:80});
});
test('new AI metadata survives rendering projection without filling missing scores',()=>{
  const value=raw();Object.assign(value.dimensions[4],{score:null,assessment:'unknown',confidence:'low',missing:['通勤和准备时间']});
  const parsed=parseDirectionRating(value),display=basicRating(null,{title:'一小时工作坊'},parsed);
  assert.ok(display.dimensions[4].score!==null);assert.equal(display.dimensions[4].confidence,'low');
  assert.deepEqual(display.dimensions[4].missing,['通勤和准备时间']);
  assert.throws(()=>parseDirectionRating({...value,dimensions:value.dimensions.map(d=>({...d,confidence:'certain'}))}));
});

test('weights assigned entirely to an inapplicable award provide no recommendation',()=>{
  const value=raw();Object.assign(value.dimensions[3],{score:null,assessment:'not_applicable',confidence:'low'});
  const rating=parseDirectionRating(value),weights={goal:0,growth:0,output:0,recognition:100,efficiency:0,interest:0};
  assert.equal(recommendationScore(rating,'balanced',weights),1);
  assert.deepEqual(weightedDirectionScore(rating,'balanced',weights),{total:null,range:{min:0,max:0},coverage:0});
});
