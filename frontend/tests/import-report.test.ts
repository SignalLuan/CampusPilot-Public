import assert from "node:assert/strict";
import test from "node:test";
import {parseImportReport, importPresentation, resourceStateLabel, isImportId} from "../lib/import-report.ts";
import {parseDetailResponse} from "../lib/api-core.ts";
import {importFixture} from "./import-fixture.ts";
import {noticePayload} from "./notice-fixture.ts";

test("retains all report evidence, archive names and conflicting date sources", () => {
  assert.deepEqual(parseImportReport(importFixture()),importFixture());
});
test("rejects malformed reports and any claim that all reading is verified", () => {
  const report = importFixture();
  for (const bad of [null,{...report,full_read_verified:true},{...report,id:"../secret"},{...report,status:"complete"},{...report,resources:[{...report.resources[0],read_state:"read"}]},{...report,resources:[{...report.resources[0],pages_read:-1}]},{...report,date_claims:[{...report.date_claims[0],date:"2026-02-30"}]},{...report,body:{...report.body,status:"complete"}},{...report,gaps:[{code:3,description:"x",resource_id:null}]}]) assert.throws(() => parseImportReport(bad));
});
test("preserves unread empty body and unknown classification instead of creating completeness", () => {
  const report = parseImportReport({...importFixture(),classification:"unknown",body:{status:"unread",text:"",sha256:null,selector:null,reason:null},coverage_status:"body_unavailable"});
  assert.equal(report.body.text,"");
  assert.match(importPresentation(report).classification,/待分类/);
  assert.match(importPresentation(report).coverage,/正文不可用/);
  assert.match(importPresentation(report).boundary,/尚未证明全部读完/);
});
test("finished and reviewed scope remain bounded while interrupted is terminal and incomplete", () => {
  const report = parseImportReport(importFixture());
  assert.match(importPresentation(report).classification,/历史报道/);
  assert.equal(importPresentation(report).poll,false);
  assert.match(importPresentation({...report,status:"interrupted"}).status,/中断/);
  assert.equal(importPresentation({...report,status:"interrupted"}).poll,false);
  assert.equal(importPresentation({...report,status:"running"}).poll,true);
  assert.match(importPresentation({...report,coverage_status:"reviewed_scope"}).coverage,/登记范围/);
  assert.match(resourceStateLabel("fetched"),/未核读/);
  assert.match(resourceStateLabel("text_extracted"),/未全部核读/);
});
test("detail inspection accepts absent/null history and strictly parses a present report", () => {
  for (const inspection of [undefined,null]) assert.equal(parseDetailResponse({...noticePayload(),source:{...noticePayload().source,inspection}}).source.inspection,null);
  assert.deepEqual(parseDetailResponse({...noticePayload(),source:{...noticePayload().source,inspection:importFixture()}}).source.inspection,importFixture());
  assert.throws(() => parseDetailResponse({...noticePayload(),source:{...noticePayload().source,inspection:{}}}));
});
test("only accepts fixed import IDs", () => {
  assert.equal(isImportId("a".repeat(32)),true);
  for (const id of ["", "A".repeat(32),"../a","a".repeat(33)]) assert.equal(isImportId(id),false);
});

test("preserves automatic browser provenance and supports older reports",()=>{
  const base=importFixture();
  const body=parseImportReport({...base,body:{...base.body,acquisition_method:"automated_public_browser",title:"活动通知",author:"中大体育",published_at:"2026年11月25日"}}).body;
  assert.equal(body.acquisition_method,"automated_public_browser");
  assert.equal(body.title,"活动通知");
  assert.equal(body.author,"中大体育");
  assert.equal(body.published_at,"2026年11月25日");
  assert.equal(parseImportReport(base).body.acquisition_method,null);
  assert.throws(()=>parseImportReport({...base,body:{...base.body,acquisition_method:"pretend_reviewed"}}));
});
test("a blocked body never presents reviewed scope as an overall successful reading", () => {
  const report=parseImportReport({...importFixture(),body:{status:"blocked",text:"",sha256:null,selector:null,reason:"验证码"},coverage_status:"reviewed_scope"});
  assert.match(importPresentation(report).coverage,/正文不可用/);
});

test("page navigation is separated while body links and attachments remain in the business resource list",()=>{
  const base=importFixture();
  const resource=base.resources[0];
  const report=parseImportReport({...base,resources:[
    {...resource,id:"body-link",kind:"link",scope:"body"},
    {...resource,id:"attachment",kind:"pdf",scope:"attachment"},
    {...resource,id:"navigation",kind:"link",scope:"page"},
    {...resource,id:"video",kind:"video",scope:"body"},
  ]});
  const view=importPresentation(report);
  assert.deepEqual(view.resourceGroups?.primary.map(r=>r.id),["body-link","attachment","video"]);
  assert.deepEqual(view.resourceGroups?.pageLinks.map(r=>r.id),["navigation"]);
});

test("resource headings preserve archive members and decode source filenames instead of displaying opaque IDs",()=>{
  const base=importFixture();
  const report=parseImportReport({...base,resources:[
    {...base.resources[0],id:"pdf-name",archive_member:null,url:"https://math.sysu.edu.cn/%E8%A7%84%E5%88%99.pdf"},
    {...base.resources[0],id:"member-name",archive_member:"文件夹/AI规则.pdf"},
  ]});
  const view=importPresentation(report);
  assert.equal(view.resourceNames?.["pdf-name"],"规则.pdf");
  assert.equal(view.resourceNames?.["member-name"],"文件夹/AI规则.pdf");
});
