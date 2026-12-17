import assert from "node:assert/strict";
import test from "node:test";
import { ApiError, createApiClient, parseUpdate, parseUpdatesResponse } from "../lib/api-core.ts";
import { workerOnline, collectionIssue, collectedReadingState } from "../lib/updates.ts";
import {mergeDiscovery,splitFavorites} from '../lib/discovery.ts';

const item = {id:"a".repeat(32),url:"https://jwb.sysu.edu.cn/article/42",title:"活动通知",publisher:"教务部",published_date:null,status:"queued",revision:1,first_seen:"2026-11-26T00:00:00+00:00",updated_at:"2026-11-26T00:00:00+00:00",core_passed:false,human_review_status:"pending",coverage:"web_body_only",unread_resources:[],location:null,deadlines:[],event_period:null};

test('image-only history never claims readable body text and keeps the gap visible',()=>{
  const parsed=parseUpdate({...item,status:'needs_review',processing_reason:'historical_backfill_text_only',body_text_available:false});
  assert.equal(parsed.body_text_available,false);
  const reading=collectedReadingState(parsed);
  assert.match(reading.message,/图片|媒体/);
  assert.doesNotMatch(reading.message,/可直接阅读/);
  assert.equal(reading.revealSource,true);
  assert.equal(parseUpdate(item).body_text_available,undefined);
  assert.throws(()=>parseUpdate({...item,body_text_available:'true'}),ApiError);
});

function page(items:unknown[], offset:number, total:number) {
  return {mode:'automatically_collected',items,total,pagination:{offset,limit:200,total,has_more:offset+items.length<total},
    schedule:{interval_seconds:3600,daily_call_limit:null},state:{paid_paused:false,live_enabled:false,watch_enabled:false,heartbeat:null,unread_candidates:0,failed_candidates:0,sources:[]}};
}

test('updates client loads old notices beyond 200 and keeps legacy feeds compatible',async()=>{
  const items=Array.from({length:205},(_,n)=>({...item,id:n.toString(16).padStart(32,'0'),url:`https://jwb.sysu.edu.cn/article/${n}`,title:`公告${n}`}));
  const urls:string[]=[];
  const api=createApiClient(undefined,async(input,init)=>{
    const url=new URL(String(input));urls.push(url.pathname+url.search);
    assert.equal(init?.method,undefined);assert.equal(init?.credentials,undefined);
    const offset=Number(url.searchParams.get('offset'));
    return Response.json(page(items.slice(offset,offset+200),offset,205));
  });
  const result=await api.updates();
  assert.equal(result.total,205);assert.equal(result.items.length,205);assert.equal(result.items[204].title,'公告204');
  const favorite=splitFavorites(mergeDiscovery([],result.items),[`notice-${items[204].id}`]);
  assert.equal(favorite.shown[0]?.title,'公告204');assert.equal(favorite.missing.length,0);
  assert.deepEqual(urls,['/api/v1/updates?offset=0&limit=200','/api/v1/updates?offset=200&limit=200']);
  const legacy=page([item],0,1);delete (legacy as {pagination?:unknown}).pagination;
  assert.equal((await createApiClient(undefined,async()=>Response.json(legacy)).updates()).items.length,1);
});

test('updates client stops reading an oversized streamed page before consuming the full body',async()=>{
  let reads=0,cancelled=false;
  const stream=new ReadableStream<Uint8Array>({pull(controller){reads++;controller.enqueue(new Uint8Array(1024*1024));if(reads===20)controller.close();},cancel(){cancelled=true;}});
  const api=createApiClient(undefined,async()=>new Response(stream));
  await assert.rejects(api.updates(),ApiError);
  assert.ok(reads<20);assert.equal(cancelled,true);
});

test('pagination parser distinguishes legacy batch count from full retained count',()=>{
  assert.equal(parseUpdatesResponse(page([item],200,201)).pagination?.total,201);
  assert.equal(parseUpdatesResponse({...page([item],0,201),total:1}).pagination?.total,201);
  for(const pagination of [
    {offset:-1,limit:200,total:201,has_more:true},
    {offset:0,limit:201,total:201,has_more:true},
    {offset:0,limit:200,total:201,has_more:false},
    {offset:0,limit:200,total:0,has_more:false},
  ]) assert.throws(()=>parseUpdatesResponse({...page([item],0,201),pagination}),ApiError);
});

test('updates client fails clearly when later pages fail, repeat, change totals or exceed bounds',async()=>{
  const first=page([item],0,2);
  for(const later of [null,page([{...item,id:'b'.repeat(32)}],0,2),page([{...item,id:'b'.repeat(32)}],1,3),page([item],1,2)]){
    let calls=0;
    const api=createApiClient(undefined,async()=>++calls===1?Response.json(first):later===null?new Response('',{status:503}):Response.json(later));
    await assert.rejects(api.updates(),ApiError);
  }
  const enormous=createApiClient(undefined,async()=>Response.json(page([item],0,1000000)));
  await assert.rejects(enormous.updates(),ApiError);
});

test("automatic notices retain their pending provenance and source title", () => {
  const result = parseUpdate(item);
  assert.equal(result.title, "活动通知");
  assert.equal(result.human_review_status, "pending");
  assert.throws(() => parseUpdate({...item,url:"javascript:alert(1)"}));
  assert.throws(() => parseUpdate({...item,human_review_status:"approved"}));
  assert.throws(() => parseUpdate({...item,core_passed:false,location:"未经校验的地点"}));
});

test("automatic feed rejects a wrong mode or inconsistent count", () => {
  assert.throws(() => parseUpdatesResponse({mode:"reviewed_public_samples",items:[item],total:1}));
  assert.throws(() => parseUpdatesResponse({mode:"automatically_collected",items:[item],total:2}));
});

test("worker activity requires watch mode and a recent heartbeat", () => {
  const now = Date.parse("2026-11-26T00:01:00Z");
  assert.equal(workerOnline({watch_enabled:true,heartbeat:"2026-11-26T00:00:00Z"}, now), true);
  assert.equal(workerOnline({watch_enabled:false,heartbeat:"2026-11-26T00:00:00Z"}, now), false);
  assert.equal(workerOnline({watch_enabled:true,heartbeat:"2026-11-25T00:00:00Z"}, now), false);
  assert.equal(workerOnline({watch_enabled:true,heartbeat:null}, now), false);
});

test("feed access and verification problems are distinct",()=>{
  assert.match(collectionIssue("wechat_client_required")??"",/微信客户端/);
  assert.match(collectionIssue("wechat_verification_required")??"",/人工验证/);
  assert.equal(collectionIssue(null),null);
});

test('text-only detail reveals saved content and never polls an unqueued report',async()=>{
  const mod=await import('../lib/updates.ts');
  assert.equal(typeof mod.collectedReadingState,'function');
  const state=mod.collectedReadingState({status:'queued',processing_reason:'source_text_only'});
  assert.equal(state.poll,false);assert.equal(state.revealSource,true);
  assert.doesNotMatch(state.message,/source_text_only/);
  assert.equal(mod.collectedReadingState({status:'extracting',processing_reason:null}).poll,true);
  assert.equal(mod.collectedReadingState({status:'failed',processing_reason:'internal_error_code'}).poll,false);
  assert.doesNotMatch(mod.collectedReadingState({status:'failed',processing_reason:'internal_error_code'}).message,/internal_error_code/);
});

test('collection status separates date skips and preserves per-source failures',()=>{
  const value=page([],0,0);
  const source={id:'wx-example',name:'测试公众号',url:'https://mp.weixin.qq.com/s/seed123',last_checked:null,next_check:null,error_code:'wechat_verification_required',article_count:2,failed_candidates:1,skipped_candidates:12,failed_articles:[{url:'https://mp.weixin.qq.com/s/failed123',error_code:'wechat_verification_required'}]};
  const result=parseUpdatesResponse({...value,state:{...value.state,skipped_candidates:12,sources:[source]}});
  assert.equal(result.state.skipped_candidates,12);
  assert.equal(result.state.sources[0].article_count,2);
  assert.equal(result.state.sources[0].failed_articles?.[0].url,source.failed_articles[0].url);
  assert.throws(()=>parseUpdatesResponse({...value,state:{...value.state,sources:[{...source,failed_articles:[{url:'javascript:alert(1)',error_code:'failed'}]}]}}));
  assert.doesNotMatch(collectionIssue('wechat_verification_required')??'',/本次读取已停止/);
});
