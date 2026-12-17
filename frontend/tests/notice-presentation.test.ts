import assert from "node:assert/strict";
import test from "node:test";
import {parseDetailResponse} from "../lib/api-core.ts";
import {applicationEmailInstructions, contactAvailability, fieldAvailability, noticeOverview, eventSchedule} from "../lib/notice-presentation.ts";
import {noticePayload} from "./notice-fixture.ts";

test("event overview preserves original hours and approximate months without fabricating precision",()=>{
  const event=parseDetailResponse(noticePayload()).extraction.event_period;
  const hour='活动于北京时间2025年1月24日上午6点至1月28日上午9点举行。';
  assert.equal(eventSchedule({...event,start_at:'2025-01-24T06:00:00+08:00',end_at:'2025-01-28T09:00:00+08:00',evidence:[{excerpt:hour}]}),hour);
  assert.equal(eventSchedule({...event,start_date:null,end_date:null,evidence:[{excerpt:'答辩与评奖（2026年9月）'}]}),'答辩与评奖（2026年9月）');
  assert.equal(eventSchedule({...event,start_date:null,end_date:null,evidence:[]}),'待核对原文');
});

test("a flagged conflict overrides any stale single cutoff and is not presented as missing source data",()=>{
  const detail=parseDetailResponse(noticePayload());
  const item={...detail.item,deadline_conflict:true,application_deadline:"2025-01-22"};
  assert.equal(noticeOverview(item).deadline,"日期存在冲突，请核对原文");
});

test("uses sourced descriptive summaries without converting per-role facts into aggregate dates or capacity", () => {
  const detail = parseDetailResponse(noticePayload());
  assert.deepEqual(noticeOverview(detail.item,detail.notice_details?.coverage,99),{
    location:"按四个岗位安排，见详情",schedule:"分岗位、分阶段进行，保留原始月日",capacity:"各岗位分别招募，见岗位安排",deadline:"原文未提供",
  });
  assert.equal(detail.item.application_deadline,null);
  assert.equal(detail.extraction.capacity.maximum,null);
});

test("falls back independently for null summary entries and preserves date-only precision", () => {
  const detail = parseDetailResponse(noticePayload());
  const item = {...detail.item,location:"南校园",application_deadline:"2026-11-29",event_start_date:"2026-12-01",event_end_date:"2026-12-01",content_summary:{location:null,schedule:null,capacity:null}};
  assert.deepEqual(noticeOverview(item,undefined,12),{
    location:"南校园",schedule:"2026年12月1日",capacity:"12 人",deadline:"2026年11月29日 · 时刻未注明",
  });
});

test("distinguishes confirmed absence from fields still needing source review", () => {
  const coverage = parseDetailResponse(noticePayload()).notice_details?.coverage;
  assert.equal(fieldAvailability(coverage,"costs"),"原文未提供");
  assert.equal(fieldAvailability(coverage,"materials"),"待核对原文");
  assert.equal(fieldAvailability(null,"costs"),"待核对原文");
});

test("keeps missing, redacted, published and unknown public-contact states distinct", () => {
  assert.equal(contactAvailability("not_provided"),"原文未提供公开报名联系方式");
  assert.equal(contactAvailability("redacted"),"公开联系方式已隐去，请查阅原公告");
  assert.equal(contactAvailability("unknown"),"公开联系方式待核对原文");
  assert.equal(contactAvailability("published"),"原文已提供公开联系方式，具体内容待核对原文");
  assert.equal(contactAvailability(undefined),"公开联系方式待核对原文");
});

test("keeps the exact email fallback condition visible and excludes unrelated evidence", () => {
  const condition = "仅当上传入口无法提交时，将作品发送至 public-entry@example.edu；请勿重复提交。";
  assert.deepEqual(applicationEmailInstructions("public-entry@example.edu",[
    {excerpt:"请先使用上传入口提交作品。"},
    {excerpt:condition},
    {excerpt:"其他问题请联系 help@example.edu。"},
  ]),[condition]);
});

test("preserves ordinary email submission wording and keeps missing context neutral", () => {
  const instructions = "请于11月30日前将申请表发送至 application@example.edu，邮件主题为报名。";
  assert.deepEqual(applicationEmailInstructions("application@example.edu",[{excerpt:instructions}]),[instructions]);
  assert.deepEqual(applicationEmailInstructions("application@example.edu",[{excerpt:"详情见报名公告。"}]),["使用方式需核对原文"]);
  assert.deepEqual(applicationEmailInstructions(null,[{excerpt:instructions}]),[]);
});
