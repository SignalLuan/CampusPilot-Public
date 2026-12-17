import test from 'node:test';
import assert from 'node:assert/strict';
import {safeReturnPath,guideSteps,guideSeen,markGuideSeen} from '../lib/user-journey.ts';
import {mainNavigation,toolNavigation} from '../lib/navigation.ts';
test('login returns only to a local product page and rejects external or recursive targets',()=>{
  assert.equal(safeReturnPath('/discover?q=比赛'),'/discover?q=比赛');
  assert.equal(safeReturnPath('/import?id=abc'),'/import?id=abc');
  for(const value of [null,'https://evil.test','//evil.test','/\\evil.test','/account?next=/account','/api/auth/session','/\n/discover','/discover%0afoo','/%2f%2fevil.test'])assert.equal(safeReturnPath(value),'/');
});
test('guide completion is per account and survives page reloads without storing profile data',()=>{
  const values=new Map<string,string>();
  const storage={getItem:(key:string)=>values.get(key)??null,setItem:(key:string,value:string)=>{values.set(key,value);}};
  assert.equal(guideSeen(storage,'a'),false);markGuideSeen(storage,'a');
  assert.equal(guideSeen(storage,'a'),true);assert.equal(guideSeen(storage,'b'),false);
  assert.equal(values.size,1);assert.equal([...values.values()][0],'seen');
});
test('optional storage failure never blocks using or dismissing the guide',()=>{
  const denied={getItem(){throw Error('denied');},setItem(){throw Error('denied');}};
  assert.equal(guideSeen(denied,'a'),false);assert.doesNotThrow(()=>markGuideSeen(denied,'a'));
});
test('guide explains each sidebar function separately in navigation order',()=>{
  assert.equal(guideSteps.length,8);
  assert.deepEqual(guideSteps.map(step=>({title:step.title,href:step.href})),[...mainNavigation,...toolNavigation].map(item=>({title:item.label,href:item.href})));
  assert.equal(new Set(guideSteps.map(step=>step.id)).size,8);
  for(const step of guideSteps){
    assert.ok(step.description&&step.action);
  }
});
test('users who completed the previous guide are not forced through the expanded guide',()=>{
  const storage={getItem:(key:string)=>key==='campuspilot.guide.v1.existing-user'?'seen':null};
  assert.equal(guideSeen(storage,'existing-user'),true);
  assert.equal(guideSeen(storage,'new-user'),false);
});
