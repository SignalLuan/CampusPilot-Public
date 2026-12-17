import test from 'node:test';
import assert from 'node:assert/strict';
import {parseSourceRequests} from '../lib/following-client.ts';
import {collectedReadingState} from '../lib/updates.ts';
const monitoring={mode:'public_links',last_checked_at:null,next_check_at:null,discovery_state:'waiting',message:'历史补查尚未完成',article_count:0};
const request={id:'a'.repeat(32),name:'测试公众号',url:'https://mp.weixin.qq.com/s/example',note:'',status:'connected',source_id:'wx-test',candidate:null,message:'已关注',created_at:'2026-12-03T12:00:00+08:00'};
test('backfill progress survives the frontend boundary without promising full coverage',()=>{
  const progress={...monitoring,window_start_at:'2026-11-03T00:00:00+08:00',backfill_state:'retrying',last_successful_at:null};
  const result=parseSourceRequests({requests:[{...request,monitoring:progress}]});
  assert.equal(result[0].monitoring?.backfill_state,'retrying');
  assert.equal(result[0].monitoring?.window_start_at,progress.window_start_at);
  assert.throws(()=>parseSourceRequests({requests:[{...request,monitoring:{...progress,backfill_state:'all_articles_complete'}}]}));
  assert.ok(parseSourceRequests({requests:[{...request,monitoring}]}));
});
test('historical source text is readable without polling or implying AI failure',()=>{
  const state=collectedReadingState({status:'needs_review',processing_reason:'historical_backfill_text_only'});
  assert.equal(state.poll,false);assert.equal(state.revealSource,true);
  assert.match(state.message,/历史补读/);assert.doesNotMatch(state.message,/失败|等待生成/);
});
