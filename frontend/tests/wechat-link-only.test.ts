import test from 'node:test';
import assert from 'node:assert/strict';
import {createElement} from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {registerHooks,createRequire} from 'node:module';
import {readFileSync,existsSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {sourceRequestFromInput,parseSourceRequests} from '../lib/following-client.ts';
import {createFollowingProxy} from '../lib/following-proxy.ts';
const {transformSync}=createRequire(import.meta.url)('next/dist/build/swc') as {transformSync:(source:string,options:Record<string,unknown>)=>{code:string}};
registerHooks({resolve(specifier,context,nextResolve){if(specifier==='next/link')specifier='next/link.js';const base=specifier.startsWith('@/')?new URL(`../${specifier.slice(2)}`,import.meta.url):specifier.startsWith('.')&&context.parentURL?.endsWith('.tsx')?new URL(specifier,context.parentURL):null;if(base)for(const ext of ['.ts','.tsx']){const candidate=new URL(`${base.href}${ext}`);if(existsSync(candidate))return nextResolve(candidate.href,context);}return nextResolve(specifier,context);},load(url,context,nextLoad){if(url.endsWith('.tsx'))return {format:'module',shortCircuit:true,source:transformSync(readFileSync(fileURLToPath(url),'utf8'),{jsc:{parser:{syntax:'typescript',tsx:true},target:'es2022',transform:{react:{runtime:'automatic'}}},module:{type:'es6'}}).code};return nextLoad(url,context);}});

const oldRequest={id:'legacy_name',name:'旧名称申请',url:'',note:'旧记录',status:'pending' as const,source_id:null,candidate:null,message:'请补充文章链接',created_at:'2026-12-01',verification:{state:'needs_link' as const,checked_at:null,message:'请补充文章链接',evidence:[],attempts:1}};

test('article input derives a nameless request from short and query WeChat article links',()=>{
  for(const url of ['https://mp.weixin.qq.com/s/Synthetic_Article-1','https://mp.weixin.qq.com/s?__biz=MzA123%3D%3D&mid=123456789&idx=1&sn=synthetic#rd']){
    assert.deepEqual(sourceRequestFromInput(` ${url} `,' 合成备注 '),{name:'',url,note:'合成备注'});
  }
});

test('article input rejects plain names and nonarticle URLs with actionable link feedback',()=>{
  for(const value of ['', '中山大学', 'https://www.sysu.edu.cn/article/123', 'https://example.org/article', 'http://mp.weixin.qq.com/s/article', '//mp.weixin.qq.com/s/article', 'https://mp.weixin.qq.com/', 'https://mp.weixin.qq.com/s', 'https://mp.weixin.qq.com/s?__biz=abc', 'https://mp.weixin.qq.com/s?__biz=abc&mid=nope', 'https://mp.weixin.qq.com/s/article/extra', 'https://mp.weixin.qq.com.evil.org/s/article', 'https://mp.weixin.qq.com@evil.org/s/article', 'https://mp.weixin.qq.com:8443/s/article']){
    assert.throws(()=>sourceRequestFromInput(value,''),/公众号文章链接/);
  }
});

test('add-account proxy refuses new name-only or official URL writes and accepts corrected retry',async()=>{
  let calls=0;
  const proxy=createFollowingProxy('http://127.0.0.1:8000',async(_input,init)=>{
    calls++;
    assert.deepEqual(JSON.parse(String(init?.body)),{name:'',url:'https://mp.weixin.qq.com/s/corrected',note:''});
    return Response.json({requests:[oldRequest]});
  },'http://127.0.0.1:3000');
  const request=(body:unknown)=>new Request('http://127.0.0.1:3000/api/following/requests',{method:'POST',headers:{origin:'http://127.0.0.1:3000',host:'127.0.0.1:3000','content-type':'application/json'},body:JSON.stringify(body)});
  for(const body of [{name:'公众号',url:'',note:''},{name:'',url:'https://www.sysu.edu.cn/article/123',note:''},{name:'用户填入名称',url:'https://mp.weixin.qq.com/s/corrected',note:''}]){
    assert.equal((await proxy(request(body),'requests')).status,422);
  }
  assert.equal(calls,0);
  assert.equal((await proxy(request(sourceRequestFromInput('https://mp.weixin.qq.com/s/corrected','')),'requests')).status,200);
  assert.equal(calls,1);
});

test('add-account form has one link entry and optional notes start collapsed',async()=>{
  const {SourceApplicationForm,FollowingSections}=await import('../components/following-view.tsx');
  const html=renderToStaticMarkup(createElement(SourceApplicationForm,{busy:false,onSubmit:()=>{}}));
  assert.match(html,/<label[^>]*>公众号文章链接<input/);
  assert.equal((html.match(/<input /g)||[]).length,1);
  assert.doesNotMatch(html,/公众号名称|只填名称|搜索公众号/);
  assert.match(html,/<details><summary>补充说明/);
  assert.doesNotMatch(html,/<details[^>]*\bopen/);
  assert.match(html,/自动识别公众号/);
  assert.match(renderToStaticMarkup(createElement(FollowingSections,{section:'requests',onChange:()=>{}})),/>添加公众号<\/button>/);
});

test('legacy name requests still parse and expose a retry and article correction entry',async()=>{
  const {SourceRequestCard}=await import('../components/following-view.tsx');
  const parsed=parseSourceRequests({requests:[oldRequest]})[0];
  assert.equal(parsed.name,'旧名称申请');assert.equal(parsed.url,'');
  const html=renderToStaticMarkup(createElement(SourceRequestCard,{item:parsed,busy:false,onConfirm:()=>{},onRecheck:()=>{}}));
  assert.match(html,/旧名称申请/);assert.match(html,/重新核验/);assert.match(html,/href="#source-input"/);
});
