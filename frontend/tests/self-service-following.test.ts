import test from 'node:test';
import assert from 'node:assert/strict';
import {createElement} from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {registerHooks,createRequire} from 'node:module';
import {readFileSync,existsSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {parseSourceRequests} from '../lib/following-client.ts';
import {createFollowingProxy} from '../lib/following-proxy.ts';
import {startSourceRequestPolling} from '../lib/following-poll.ts';
const {transformSync}=createRequire(import.meta.url)('next/dist/build/swc') as {transformSync:(source:string,options:Record<string,unknown>)=>{code:string}};
registerHooks({resolve(specifier,context,nextResolve){if(specifier==='next/link')specifier='next/link.js';const base=specifier.startsWith('@/')?new URL(`../${specifier.slice(2)}`,import.meta.url):specifier.startsWith('.')&&context.parentURL?.endsWith('.tsx')?new URL(specifier,context.parentURL):null;if(base)for(const ext of ['.ts','.tsx']){const candidate=new URL(`${base.href}${ext}`);if(existsSync(candidate))return nextResolve(candidate.href,context);}return nextResolve(specifier,context);},load(url,context,nextLoad){if(url.endsWith('.tsx'))return {format:'module',shortCircuit:true,source:transformSync(readFileSync(fileURLToPath(url),'utf8'),{jsc:{parser:{syntax:'typescript',tsx:true},target:'es2022',transform:{react:{runtime:'automatic'}}},module:{type:'es6'}}).code};return nextLoad(url,context);}});

const pending={id:'a'.repeat(32),name:'合成来源',url:'https://mp.weixin.qq.com/s/synthetic-source',note:'',status:'pending' as const,source_id:null,candidate:null,message:'已从文章识别公众号名称；公开正文已读取，等待管理员审核接入。',created_at:'2026-12-02',registration_ready:true,verification:{state:'needs_review' as const,message:'等待管理员审核接入。',evidence:[],attempts:1,checked_at:'2026-12-02'}};
const monitoring={mode:'public_links',last_checked_at:'2026-12-02T01:00:00Z',next_check_at:'2026-12-02T02:00:00Z',discovery_state:'limited',message:'公开检索要求验证，本次未确认新文章。',article_count:2};

test('ordinary member has self connect button for old review pending record without administrator wording',async()=>{
  const {SourceRequestCard}=await import('../components/following-view.tsx');
  const html=renderToStaticMarkup(createElement(SourceRequestCard,{item:pending,busy:false,onConfirm:()=>{},onConnect:()=>{}}));
  assert.match(html,/接入并关注/);assert.doesNotMatch(html,/等待管理员|待人工核对/);
});
test('self connect proxy only calls fixed owner endpoint and preserves credentials',async()=>{
  const proxy=createFollowingProxy('http://127.0.0.1:8000',async(input,init)=>{
    assert.equal(String(input),'http://127.0.0.1:8000/api/v1/me/source-requests/connect');
    assert.equal(new Headers(init?.headers).get('cookie'),'campuspilot_session=synthetic');
    assert.deepEqual(JSON.parse(String(init?.body)),{request_id:pending.id});
    return Response.json({requests:[pending]});
  },'http://127.0.0.1:3000');
  const request=(body:unknown)=>new Request('http://127.0.0.1:3000/api/following/connect',{method:'POST',headers:{origin:'http://127.0.0.1:3000',host:'127.0.0.1:3000',cookie:'campuspilot_session=synthetic','content-type':'application/json'},body:JSON.stringify(body)});
  assert.equal((await proxy(request({request_id:pending.id}),'connect')).status,200);
  assert.equal((await proxy(request({request_id:pending.id,owner_id:'spoofed'}),'connect')).status,422);
});
test('monitor state is parsed and displayed independently of old collection success',async()=>{
  const {SourceRequestCard}=await import('../components/following-view.tsx');
  const item={...pending,status:'connected',registration_ready:false,collection_state:'collected',monitoring};
  const parsed=parseSourceRequests({requests:[item]})[0];
  assert.deepEqual(parsed.monitoring,monitoring);
  const html=renderToStaticMarkup(createElement(SourceRequestCard,{item:parsed,busy:false,onConfirm:()=>{}}));
  assert.match(html,/最近检查/);assert.match(html,/下次检查/);assert.match(html,/公开检索要求验证/);
  assert.throws(()=>parseSourceRequests({requests:[{...item,monitoring:{...monitoring,article_count:-1}}]}));
});
test('connected monitor refreshes periodically without requiring first collection to stay pending',()=>{
  const tasks:number[]=[];
  const item=parseSourceRequests({requests:[{...pending,status:'connected',monitoring,collection_state:'collected'}]})[0];
  const stop=startSourceRequestPolling({initial:[item],read:async()=>[item],onUpdate:()=>{},onError:()=>{},schedule:(_run,delay)=>{tasks.push(delay);return 1;},cancel:()=>{}});
  assert.deepEqual(tasks,[30000]);stop();
});
