import assert from 'node:assert/strict';
import test from 'node:test';
import {registerHooks,createRequire} from 'node:module';
import {readFileSync,existsSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {createElement} from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {importFixture} from './import-fixture.ts';
import {parseImportReport} from '../lib/import-report.ts';
const {transformSync}=createRequire(import.meta.url)('next/dist/build/swc') as {transformSync:(source:string,options:Record<string,unknown>)=>{code:string}};
registerHooks({resolve(specifier,context,nextResolve){if(specifier==='next/link')specifier='next/link.js';const base=specifier.startsWith('@/')?new URL('../'+specifier.slice(2),import.meta.url):specifier.startsWith('.')&&context.parentURL?.endsWith('.tsx')?new URL(specifier,context.parentURL):null;if(base)for(const extension of ['.ts','.tsx']){const candidate=new URL(base.href+extension);if(existsSync(candidate))return nextResolve(candidate.href,context);}return nextResolve(specifier,context);},load(url,context,nextLoad){if(url.endsWith('.tsx'))return {format:'module',shortCircuit:true,source:transformSync(readFileSync(fileURLToPath(url),'utf8'),{jsc:{parser:{syntax:'typescript',tsx:true},target:'es2022',transform:{react:{runtime:'automatic'}}},module:{type:'es6'}}).code};return nextLoad(url,context);}});
const {ActivityReport}=await import('../components/activity-report.tsx');
test('an in-progress report never offers the misleading legacy reimport prompt',()=>{
  for(const status of ['queued','running'] as const){
    const report=parseImportReport({...importFixture(),status,activity:null});
    const html=renderToStaticMarkup(createElement(ActivityReport,{report,onRegenerate:()=>{}}));
    assert.doesNotMatch(html,/旧记录保留了来源读取检查|重新导入并生成活动报告/);
    assert.match(html,/保存|处理|读取|等待/);
  }
});

const sections=['overview','schedule','eligibility','materials','application','costs','contact','rules'].map(id=>({id,title:id,availability:'needs_review',items:[]}));
test('failed extraction exposes its reason without presenting empty activity sections',()=>{
  const warning='模型返回的引用结构无效；已保留正文和读取结果。';
  const report=parseImportReport({...importFixture(),activity:{status:'failed',title:null,summary:null,method:null,warnings:[warning],sections}});
  const html=renderToStaticMarkup(createElement(ActivityReport,{report,onRegenerate:()=>{}}));
  assert.match(html,/<div class="activity-notice"[^>]*>.*模型返回的引用结构无效/);
  assert.doesNotMatch(html,/class="activity-nav"|class="activity-section"|暂未提取到明确信息/);
  assert.match(html,/原文已保留|正文已保留/);
  assert.match(html,/重新导入来源/);
  assert.match(html,/读取检查与来源详情/);
});

test('pending and unavailable extraction do not present empty participation fields',()=>{
  for(const status of ['pending','unavailable']){
    const report=parseImportReport({...importFixture(),activity:{status,title:null,summary:null,method:null,warnings:[],sections}});
    const html=renderToStaticMarkup(createElement(ActivityReport,{report}));
    assert.doesNotMatch(html,/class="activity-nav"|class="activity-section"/);
  }
});
