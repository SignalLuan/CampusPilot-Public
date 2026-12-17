import test from 'node:test';
import assert from 'node:assert/strict';
import {registerHooks,createRequire} from 'node:module';
import {readFileSync,existsSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {createElement} from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import type {ActionDraft} from '../lib/actions-client.ts';
const {transformSync}=createRequire(import.meta.url)('next/dist/build/swc') as {transformSync:(source:string,options:Record<string,unknown>)=>{code:string}};
registerHooks({resolve(specifier,context,nextResolve){if(specifier==='next/link')specifier='next/link.js';const base=specifier.startsWith('@/')?new URL(`../${specifier.slice(2)}`,import.meta.url):specifier.startsWith('.')&&context.parentURL?.endsWith('.tsx')?new URL(specifier,context.parentURL):null;if(base)for(const ext of ['.ts','.tsx']){const candidate=new URL(`${base.href}${ext}`);if(existsSync(candidate))return nextResolve(candidate.href,context);}return nextResolve(specifier,context);},load(url,context,nextLoad){if(url.endsWith('.tsx'))return {format:'module',shortCircuit:true,source:transformSync(readFileSync(fileURLToPath(url),'utf8'),{jsc:{parser:{syntax:'typescript',tsx:true},target:'es2022',transform:{react:{runtime:'automatic'}}},module:{type:'es6'}}).code};return nextLoad(url,context);}});
const draft:ActionDraft={id:'a'.repeat(32),status:'pending',revision:1,title:'学习目标',notice_ids:[],facts:{},tasks:[{title:'练习函数',notes:'',due_date:null,due_kind:'unset'}],checks:[],sources:[],expires_at:'2026-12-01T00:00:00Z',project_id:null};

test('expired plan has visible reason and regeneration while cancellation stays enabled',async()=>{
  const view=await import('../components/actions.tsx');assert.equal(typeof view.ActionDraftControls,'function');
  const html=renderToStaticMarkup(createElement(view.ActionDraftControls,{draft:{...draft,blocked_reason:'draft_expired'},busy:false,dirty:false,error:'',onConfirm:()=>{},onCancel:()=>{},onEdit:()=>{}}));
  assert.match(html,/disabled=""[^>]*>确认并创建项目/);assert.doesNotMatch(html,/disabled=""[^>]*>取消/);
  assert.match(html,/过期/);assert.match(html,/重新生成计划/);assert.match(html,/assistant\?plan=1/);
});
test('operation failure is displayed next to action buttons rather than only at top of long plan',async()=>{
  const view=await import('../components/actions.tsx');assert.equal(typeof view.ActionDraftControls,'function');
  const html=renderToStaticMarkup(createElement(view.ActionDraftControls,{draft,busy:false,dirty:false,error:'原通知已更新，请重新核对。',onConfirm:()=>{},onCancel:()=>{},onEdit:()=>{}}));
  assert.match(html,/确认并创建项目/);assert.match(html,/role="alert"/);assert.match(html,/原通知已更新/);
});
test('successful confirmation uses its authoritative result without a second failing GET',async()=>{
  const mod=await import('../lib/actions-client.ts');assert.equal(typeof mod.finishDraft,'function');
  let calls=0;
  const project={id:'b'.repeat(32),title:'学习目标',sources:[],tasks:[{...draft.tasks[0],id:'c'.repeat(32),done:false,revision:1}]};
  const result=await mod.finishDraft(draft,'confirm',async(path,method,body)=>{
    calls++;assert.equal(path,'drafts/'+draft.id+'/confirm');assert.equal(method,'POST');assert.deepEqual(body,{revision:1});
    if(calls>1)throw new Error('synthetic failed GET');return project;
  });
  assert.equal(calls,1);assert.equal(result.draft.status,'confirmed');assert.equal(result.project?.id,project.id);
});
test('successful cancellation adopts the returned terminal revision directly',async()=>{
  const mod=await import('../lib/actions-client.ts');assert.equal(typeof mod.finishDraft,'function');let calls=0;
  const result=await mod.finishDraft(draft,'cancel',async()=>{calls++;return {...draft,status:'cancelled',revision:2,blocked_reason:null};});
  assert.equal(calls,1);assert.equal(result.draft.status,'cancelled');assert.equal(result.draft.revision,2);assert.equal(result.project,null);
});
