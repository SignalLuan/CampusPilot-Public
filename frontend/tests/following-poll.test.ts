import test from 'node:test';
import assert from 'node:assert/strict';
import type {SourceRequest} from '../lib/following-client.ts';
const queued:SourceRequest={id:'r1',name:'来源',url:'',note:'',status:'pending',source_id:null,candidate:null,message:'',created_at:'2026-11-28',verification:{state:'queued',checked_at:null,message:'',evidence:[],attempts:0}};
test('verification polling runs every three seconds through checking and stops after a terminal update',async()=>{
  const mod=await import('../lib/following-poll.ts').catch(()=>null);assert.ok(mod,'request poller implemented');
  const tasks:(()=>Promise<void>)[]=[];let reads=0;const updates:SourceRequest[][]=[];
  const stop=mod.startSourceRequestPolling({initial:[queued],read:async()=>{reads++;return [{...queued,verification:{...queued.verification!,state:reads===1?'checking':'needs_review'}}];},onUpdate:value=>updates.push(value),onError:()=>assert.fail('no error'),schedule:(run,delay)=>{assert.equal(delay,3000);tasks.push(run);return tasks.length;},cancel:()=>{}});
  const first=tasks.shift();assert.ok(first);await first();assert.equal(reads,1);assert.equal(tasks.length,1);
  const second=tasks.shift();assert.ok(second);await second();assert.equal(reads,2);assert.equal(updates.length,2);assert.equal(tasks.length,0);stop();
  mod.startSourceRequestPolling({initial:[{...queued,verification:{...queued.verification!,state:'verified'}}],read:async()=>assert.fail('terminal does not poll'),onUpdate:()=>{},onError:()=>{},schedule:()=>assert.fail('terminal never schedules'),cancel:()=>{}});
});
test('stopping a poller discards an in-flight reply from the previous identity',async()=>{
  const mod=await import('../lib/following-poll.ts').catch(()=>null);assert.ok(mod,'request poller implemented');
  const tasks:(()=>Promise<void>)[]=[];let resolveRead!:(value:SourceRequest[])=>void,updated=false;
  const pending=new Promise<SourceRequest[]>(resolve=>{resolveRead=resolve;});
  const stop=mod.startSourceRequestPolling({initial:[queued],read:()=>pending,onUpdate:()=>{updated=true;},onError:()=>assert.fail('no error'),schedule:run=>{tasks.push(run);return 1;},cancel:()=>{}});
  const run=tasks.shift();assert.ok(run);const inFlight=run();stop();resolveRead([queued]);await inFlight;assert.equal(updated,false);assert.equal(tasks.length,0);
});

test('approved sources continue polling until their first collection finishes',async()=>{
  const {startSourceRequestPolling}=await import('../lib/following-poll.ts');
  const tasks:(()=>Promise<void>)[]=[];
  const item:SourceRequest={...queued,verification:{...queued.verification!,state:'verified'},collection_state:'queued'};
  let collected=false;
  startSourceRequestPolling({initial:[item],read:async()=>[{...item,collection_state:'collected'}],onUpdate:items=>{collected=items[0].collection_state==='collected';},onError:()=>assert.fail('no error'),schedule:run=>{tasks.push(run);return 1;},cancel:()=>{}});
  assert.equal(tasks.length,1);await tasks.shift()!();assert.equal(collected,true);assert.equal(tasks.length,0);
});
