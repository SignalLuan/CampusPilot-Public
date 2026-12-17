import assert from "node:assert/strict";
import test from "node:test";
import {registerHooks,createRequire} from "node:module";
import {readFileSync,existsSync} from "node:fs";
import {fileURLToPath} from "node:url";
import {createElement} from "react";
import {renderToStaticMarkup} from "react-dom/server";
import {importFixture} from "./import-fixture.ts";
import {parseImportReport,ACTIVITY_SECTIONS} from "../lib/import-report.ts";

const {transformSync}=createRequire(import.meta.url)("next/dist/build/swc") as {transformSync:(source:string,options:Record<string,unknown>)=>{code:string}};
// Exercise the actual TSX on Node using Next's installed compiler and runtime.
registerHooks({
  resolve(specifier,context,nextResolve) {
    if(specifier === "next/link") specifier="next/link.js";
    const base=specifier.startsWith("@/") ? new URL(`../${specifier.slice(2)}`,import.meta.url) : specifier.startsWith(".") && context.parentURL?.endsWith(".tsx") ? new URL(specifier,context.parentURL) : null;
    if(base) for(const extension of [".ts",".tsx"]) {
      const candidate=new URL(`${base.href}${extension}`);
      if(existsSync(candidate)) return nextResolve(candidate.href,context);
    }
    return nextResolve(specifier,context);
  },
  load(url,context,nextLoad) {
    if(url.endsWith(".tsx")) return {format:"module",shortCircuit:true,source:transformSync(readFileSync(fileURLToPath(url),"utf8"),{jsc:{parser:{syntax:"typescript",tsx:true},target:"es2022",transform:{react:{runtime:"automatic"}}},module:{type:"es6"}}).code};
    return nextLoad(url,context);
  },
});
const {ActivityReport}=await import("../components/activity-report.tsx");
function rendered(activity:unknown=null,resources:unknown[]=[]) {
  const base=importFixture();
  const report=parseImportReport({...base,body:{...base.body,text:"公开活动。",title:"公开活动"},date_conflicts:[],resources,activity});
  return renderToStaticMarkup(createElement(ActivityReport,{report,onRegenerate:()=>{}}));
}
const activity=()=>({status:"ready",title:"公开活动",summary:"来源信息整理",method:"deepseek",warnings:[],sections:Object.entries(ACTIVITY_SECTIONS).map(([id,title])=>({id,title,availability:id==="overview" ? "provided" : "needs_review",items:id==="overview" ? [{text:"公开活动",evidence:[{source_id:"body",excerpt:"公开活动。"}]}] : []}))});

test("rendered activity keeps all eight sections and expands evidence through disclosure",()=>{
  const html=rendered(activity());
  for(const title of Object.values(ACTIVITY_SECTIONS)) assert.match(html,new RegExp(`<h3>${title}</h3>`));
  assert.match(html,/<details class="evidence section-evidence"><summary>查看原文依据与完整信息/);
  assert.match(html,/<blockquote>公开活动。<\/blockquote>/);
  assert.match(html,/href="https:\/\/math.sysu.edu.cn\/notice" target="_blank" rel="noopener noreferrer"/);
  assert.match(html,/AI 辅助整理，待复核/);
  assert.match(html,/<details class="source-disclosure activity-inspection"><summary>读取检查与来源详情/);
});
test("old report rendering clearly offers a new import instead of implying refresh generates activity",()=>{
  const html=rendered();
  assert.match(html,/此记录尚未生成活动信息报告/);
  assert.match(html,/刷新只会回读已有记录/);
  assert.match(html,/重新导入并生成活动报告<\/button>/);
  assert.doesNotMatch(html,/activity-sections/);
});
test("OCR renders as escaped text with source links while photos remain nested details",()=>{
  const resource=importFixture().resources[0];
  const html=rendered(activity(),[
    {...resource,id:"poster",kind:"image",ocr_text:"海报<script>危险</script>",content_role:"text"},
    {...resource,id:"photo",kind:"image",ocr_text:"",content_role:"unknown"},
    {...resource,id:"decor",kind:"image",ocr_text:null,content_role:"decoration"},
  ]);
  assert.match(html,/海报&lt;script&gt;危险&lt;\/script&gt;/);
  assert.match(html,/识别文字 · 待核对原图/);
  assert.match(html,/待核对图片 1 张/);
  assert.match(html,/<details class="source-disclosure"><summary>查看尚未取得有效文字的图片（1 张）/);
  assert.match(html,/<details class="source-disclosure"><summary>查看装饰或无文字内容登记（1 张）/);
  assert.doesNotMatch(html,/<img|<script>/);
});
test("pending and failed activity render explicit incomplete states",()=>{
  assert.match(rendered({...activity(),status:"pending"}),/正在整理正文和图片文字/);
  assert.match(rendered({...activity(),status:"failed"}),/本次信息整理失败，不能据此判断原文缺少信息/);
  assert.match(rendered({...activity(),status:"unavailable"}),/本次来源不足以生成信息报告/);
});

test("activity costs heading includes rewards and sports credits",()=>{
  const html=rendered(activity());
  assert.match(html,/<h3>费用与奖励<\/h3>/);
});

test("poster-only OCR report retains eight sections and identifies image evidence accurately",()=>{
  const base=importFixture(),poster={...base.resources[0],id:"poster",kind:"image",scope:"body",url:"https://math.sysu.edu.cn/poster.png",archive_member:null,ocr_text:"公开活动。",content_role:"text"};
  const posterActivity=activity();
  posterActivity.sections[0].items[0].evidence[0].source_id="poster";
  const report=parseImportReport({...base,body:{...base.body,status:"failed",text:"",reason:"未提取到正文文字"},date_conflicts:[],resources:[poster],activity:posterActivity});
  const html=renderToStaticMarkup(createElement(ActivityReport,{report}));
  for(const title of Object.values(ACTIVITY_SECTIONS)) assert.match(html,new RegExp(`<h3>${title}</h3>`));
  assert.match(html,/正文没有可提取文字，本报告依据图片识别文字整理，可能有误差，请核对原图/);
  assert.doesNotMatch(html,/以下信息无法作为完整公告使用/);
  assert.match(html,/出处：poster.png/);
  assert.match(html,/href="https:\/\/math.sysu.edu.cn\/poster.png"/);
});

test("body failure without usable body-image OCR retains the unavailable-body warning",()=>{
  const base=importFixture();
  const report=parseImportReport({...base,body:{...base.body,status:"failed",text:""},resources:[],activity:null});
  const html=renderToStaticMarkup(createElement(ActivityReport,{report}));
  assert.match(html,/尚未取得可用正文，以下信息无法作为完整公告使用/);
  assert.doesNotMatch(html,/本报告依据图片识别文字整理/);
});

test("automatic opening report uses the shared eight-section reader and opening labels",()=>{
  const base=importFixture();
  const report=parseImportReport({...base,origin:'automatic',classification:'opening_information',body:{...base.body,text:'公开活动。'},resources:[],date_conflicts:[],activity:activity()});
  const html=renderToStaticMarkup(createElement(ActivityReport,{report}));
  assert.match(html,/自动发现 · 开放资讯/);
  assert.match(html,/<h3>开放时间与地点<\/h3>/);
  assert.match(html,/<h3>使用与预约<\/h3>/);
  assert.doesNotMatch(html,/确认参与条件与报名状态|尚未提取到明确截止时间/);
  assert.equal((html.match(/class="activity-section"/g)||[]).length,8);
});

test('compact report combines date, time and venue and folds evidence once per section',()=>{
  const base=importFixture();
  const lines=['活动时间','11月02日','15:00-16:30','活动地点','广州校区东校园','环境科学工程学院A206','活动方式','线下工作坊'];
  const items=lines.map(text=>({text,evidence:[{source_id:'body',excerpt:text}]}));
  const a=activity();
  a.sections[1]={...a.sections[1],availability:'provided',items};
  const report=parseImportReport({...base,body:{...base.body,text:'公开活动。\n'+lines.join('\n')},resources:[],date_conflicts:[],activity:{...a,sections:a.sections.map(s=>({...s,key_points:s.id==='overview'?[{text:'帮助教师掌握AI教学工具的一场实操工作坊。',evidence:[{source_id:'body',excerpt:'公开活动。'}]}]:s.id==='schedule'?[{text:'11月2日 15:00–16:30',evidence:[{source_id:'body',excerpt:'11月02日'},{source_id:'body',excerpt:'15:00-16:30'}]},{text:'广州校区东校园环境科学工程学院A206 · 线下工作坊',evidence:[{source_id:'body',excerpt:'广州校区东校园'},{source_id:'body',excerpt:'环境科学工程学院A206'},{source_id:'body',excerpt:'线下工作坊'}]}]:[]}))}});
  const html=renderToStaticMarkup(createElement(ActivityReport,{report}));
  assert.match(html,/<p class="activity-key-point">11月2日 15:00–16:30<\/p>/);
  assert.match(html,/<p class="activity-key-point">广州校区东校园环境科学工程学院A206 · 线下工作坊<\/p>/);
  assert.match(html,/<p class="activity-key-point">帮助教师掌握AI教学工具的一场实操工作坊。<\/p>/);
  assert.doesNotMatch(html,/查看本项原文依据/);
  assert.match(html,/<details class="evidence section-evidence"><summary>查看原文依据与完整信息/);
});

test('compact summaries still reject a made-up evidence excerpt',()=>{
  const base=importFixture(),a=activity();
  assert.throws(()=>parseImportReport({...base,body:{...base.body,text:'公开活动。'},activity:{...a,sections:a.sections.map(s=>({...s,key_points:[{text:'摘要',evidence:[{source_id:'body',excerpt:'不存在的日期'}]}]}))}}));
});
