import assert from "node:assert/strict";
import test from "node:test";
import * as reports from "../lib/import-report.ts";
import {importFixture} from "./import-fixture.ts";
import {pollImport} from "../lib/import-client.ts";

// Synthetic facts only: not an alternative source for runtime imports.
const ids=["overview","schedule","eligibility","materials","application","costs","contact","rules"];
function payload() {
  const base=importFixture();
  return {...base,body:{...base.body,text:"公开活动。11月30日在南校园。"},resources:[{...base.resources[0],ocr_text:"仅限在校学生。",content_role:"text"}],activity:{status:"ready",title:"公开活动",summary:"公开活动的信息整理",method:"deepseek",warnings:["报名状态需要发布方确认"],sections:ids.map((id,index)=>({id,title:id,availability:index===0 ? "provided" : "needs_review",items:index===0 ? [{text:"公开活动",evidence:[{source_id:"body",excerpt:"公开活动。"}]}] : []}))}};
}
test("activity parser retains eight sections, model method and exact evidence",()=>{
  const source=payload();
  assert.deepEqual(reports.parseImportReport(source).activity,source.activity);
});
test("older reports and missing resource OCR normalize to explicit unknown values",()=>{
  const {activity,...legacy}=importFixture();
  const {ocr_text,content_role,...resource}=legacy.resources[0];
  const report=reports.parseImportReport({...legacy,resources:[resource]});
  assert.equal(report.activity,null);
  assert.equal(report.resources[0].ocr_text,null);
  assert.equal(report.resources[0].content_role,"unknown");
  assert.equal(reports.parseImportReport({...importFixture(),activity:null}).activity,null);
});
test("activity parser rejects invalid shape, status, method and duplicate or missing sections",()=>{
  const p=payload(),a=p.activity;
  for(const activity of [{...a,status:"reviewed"},{...a,method:"human"},{...a,sections:a.sections.slice(1)},{...a,sections:a.sections.map(()=>a.sections[0])},{...a,warnings:"none"}]) assert.throws(()=>reports.parseImportReport({...p,activity}));
});
test("provided facts require nonempty evidence grounded in the exact source",()=>{
  const p=payload(),section=p.activity.sections[0];
  for(const evidence of [[],[{source_id:"body",excerpt:""}],[{source_id:"body",excerpt:"没有出现的事实"}],[{source_id:"unknown-resource",excerpt:"公开活动。"}]]) {
    assert.throws(()=>reports.parseImportReport({...p,activity:{...p.activity,sections:[{...section,items:[{text:"活动",evidence}]},...p.activity.sections.slice(1)]}}));
  }
});
test("OCR provenance accepts resource evidence and rejects cross-source excerpts",()=>{
  const p=payload();
  const sections=p.activity.sections.map(s=>s.id==="eligibility" ? {...s,availability:"provided",items:[{text:"仅限在校学生",evidence:[{source_id:"r1",excerpt:"仅限在校学生。"}]}]} : s);
  assert.equal(reports.parseImportReport({...p,activity:{...p.activity,sections}}).activity?.sections[2].items[0].evidence[0].source_id,"r1");
  sections[2].items[0].evidence[0].source_id="body";
  assert.throws(()=>reports.parseImportReport({...p,activity:{...p.activity,sections}}));
});
test("not-stated sections cannot carry facts and provided cannot be empty",()=>{
  const p=payload();
  for(const section of [{...p.activity.sections[0],availability:"not_stated"},{...p.activity.sections[0],items:[]}]) assert.throws(()=>reports.parseImportReport({...p,activity:{...p.activity,sections:[section,...p.activity.sections.slice(1)]}}));
});
test("activity states never imply human review or registration readiness",()=>{
  const report=reports.parseImportReport(payload());
  const ready=reports.activityPresentation(report);
  assert.match(ready.boundary,/AI 辅助.*待复核/);
  assert.match(ready.boundary,/报名/);
  assert.equal(ready.sections.length,8);
  assert.match(ready.sections[1].availabilityLabel,/待核对/);
  assert.match(reports.activityPresentation({...report,activity:null}).status,/尚未生成/);
  for(const status of ["failed","unavailable","pending"] as const) assert.notEqual(reports.activityPresentation({...report,activity:{...report.activity!,status}}).status,ready.status);
});

test('campus news shows populated information sections with no empty registration checklist',()=>{
  const report=reports.parseImportReport({...payload(),classification:'information_notice'});
  const view=reports.activityPresentation(report);
  assert.match(view.status,/资讯/);
  assert.doesNotMatch(view.boundary,/报名/);
  assert.deepEqual(view.sections.map(s=>s.title),['资讯概况']);
  assert.equal(view.sections[0].items[0].text,'公开活动');
});

test('news deadline relocation preserves its evidence without leaving an empty time section',()=>{
  const p=payload(),text='报名截止11月30日';
  const report=reports.parseImportReport({...p,classification:'information_notice',body:{...p.body,text},activity:{...p.activity,sections:p.activity.sections.map(s=>({...s,availability:s.id==='schedule'?'provided':'needs_review',items:s.id==='schedule'?[{text,evidence:[{source_id:'body',excerpt:text}]}]:[]}))}});
  const view=reports.activityPresentation(report);
  assert.deepEqual(view.sections.map(s=>s.id),['application']);
  assert.equal(view.sections[0].keyPoints[0].text,text);
  assert.deepEqual(view.sections[0].keyPoints[0].evidence,[{source_id:'body',excerpt:text}]);
});
test("confirmed absence remains distinct from incomplete reading",()=>{
  const p=payload();p.activity.sections[5].availability="not_stated";
  const view=reports.activityPresentation(reports.parseImportReport(p));
  assert.equal(view.sections[5].availabilityLabel,"已读来源未提供");
  assert.equal(view.sections[6].availabilityLabel,"待核对原文");
});
test("image groups show OCR text while decoration and unknown photos stay secondary",()=>{
  const p=payload(),r=p.resources[0];
  const report=reports.parseImportReport({...p,resources:[
    {...r,id:"poster",kind:"image",ocr_text:"活动安排",content_role:"text"},
    {...r,id:"photo",kind:"image",ocr_text:null,content_role:"decoration"},
    {...r,id:"unread",kind:"image",ocr_text:null,content_role:"unknown",gap:"未识别"},
    {...r,id:"empty",kind:"image",ocr_text:" ",content_role:"text"},
    {...r,id:"r1",kind:"pdf",ocr_text:null,content_role:"unknown"},
  ]});
  const groups=reports.importPresentation(report).resourceGroups;
  assert.deepEqual(groups.primary.map(r=>r.id),["r1"]);
  assert.deepEqual(groups.textImages.map(r=>r.id),["poster"]);
  assert.deepEqual(groups.decorations.map(r=>r.id),["photo"]);
  assert.deepEqual(groups.unknownImages.map(r=>r.id),["unread","empty"]);
  assert.equal(report.gaps.length,1);
});
test("invalid OCR and image-role types fail closed",()=>{
  const p=payload();
  for(const resource of [{...p.resources[0],ocr_text:42},{...p.resources[0],content_role:"all_read"}]) assert.throws(()=>reports.parseImportReport({...p,resources:[resource]}));
});
test("default polling tolerates OCR plus model work beyond the previous 80-read budget",async()=>{
  let reads=0;
  await pollImport("a".repeat(32),()=>{},{now:()=>reads*1500,wait:async()=>{},fetcher:async()=>Response.json({...importFixture(),status:++reads===150 ? "finished" : "running"})});
  assert.equal(reads,150);
});
test("default polling remains bounded at 240 reads and preserves running snapshots",async()=>{
  let reads=0;
  await assert.rejects(()=>pollImport("a".repeat(32),()=>{},{now:()=>0,wait:async()=>{},fetcher:async()=>{if(++reads>240) throw Error("guard");return Response.json({...importFixture(),status:"running"});}}),/暂停自动刷新/);
  assert.equal(reads,240);
});
test("default elapsed limit remains bounded at 360 seconds",async()=>{
  let clock=0,reads=0;
  await assert.rejects(()=>pollImport("a".repeat(32),()=>{},{now:()=>clock,wait:async()=>{clock=reads===1 ? 150000 : 360000;},fetcher:async()=>{reads++;return Response.json({...importFixture(),status:"running"});}}),/暂停自动刷新/);
  assert.equal(reads,2);
});

test('legacy schedules keep distinct event pairs and expose registration deadlines under application',()=>{
  const p=payload();
  const lines=['活动时间','11月2日','15:00-16:30','活动地点','东校园A206','活动时间','11月3日','16:00-17:00','活动地点','南校园B101','报名截止：11月1日'];
  p.body.text=lines.join('\n');
  p.activity.sections=p.activity.sections.map(s=>({...s,availability:s.id==='schedule'?'provided':'needs_review',items:s.id==='schedule'?lines.map(text=>({text,evidence:[{source_id:'body',excerpt:text}]})):[]}));
  const view=reports.activityPresentation(reports.parseImportReport(p));
  assert.deepEqual(view.sections[1].keyPoints.map(p=>p.text),['11月2日 15:00-16:30','东校园A206','11月3日 16:00-17:00','南校园B101']);
  assert.ok(view.sections[4].keyPoints.some(p=>p.text.includes('报名截止：11月1日')));
});

test('a split deadline label and date never become part of the activity venue',()=>{
  const p=payload(),lines=['活动时间','11月2日','15:00-16:30','活动地点','东校园A206','报名截止','11月1日','22:00'];
  p.body.text=lines.join('\n');
  p.activity.sections=p.activity.sections.map(s=>({...s,availability:s.id==='schedule'?'provided':'needs_review',items:s.id==='schedule'?lines.map(text=>({text,evidence:[{source_id:'body',excerpt:text}]})):[]}));
  const view=reports.activityPresentation(reports.parseImportReport(p));
  assert.deepEqual(view.sections[1].keyPoints.map(p=>p.text),['11月2日 15:00-16:30','东校园A206']);
  assert.ok(view.sections[4].keyPoints.some(p=>p.text==='报名截止 11月1日 22:00'&&p.evidence.length===3));
});

function scheduleView(lines:string[]) {
  const p=payload();
  p.body.text=lines.join('\n');
  p.activity.sections=p.activity.sections.map(s=>({...s,availability:s.id==='schedule'?'provided':'needs_review',items:s.id==='schedule'?lines.map(text=>({text,evidence:[{source_id:'body',excerpt:text}]})):[]}));
  return reports.activityPresentation(reports.parseImportReport(p));
}

test('a Chinese deadline date and time split across lines join the application block, not the venue',()=>{
  const view=scheduleView(['活动时间','11月2日','15:00-16:30','活动地点','东校园A206','报名截止','十一月一日','晚上十点']);
  assert.deepEqual(view.sections[1].keyPoints.map(p=>p.text),['11月2日 15:00-16:30','东校园A206']);
  const deadline=view.sections[4].keyPoints.find(p=>p.text.startsWith('报名截止'));
  assert.equal(deadline?.text,'报名截止 十一月一日 晚上十点');
  assert.deepEqual(deadline?.evidence.map(e=>e.excerpt),['报名截止','十一月一日','晚上十点']);
});

test('a Chinese venue number stays a venue and never becomes a deadline value',()=>{
  const view=scheduleView(['活动时间','11月2日','15:00-16:30','活动地点','东校园十一号楼A206','报名截止','十一月一日','晚上十点']);
  assert.deepEqual(view.sections[1].keyPoints.map(p=>p.text),['11月2日 15:00-16:30','东校园十一号楼A206']);
  assert.equal(view.sections[4].keyPoints.find(p=>p.text.startsWith('报名截止'))?.text,'报名截止 十一月一日 晚上十点');
});

test('deadline grouping stops at the next field label',()=>{
  const view=scheduleView(['活动时间','11月2日','15:00-16:30','报名截止','十一月一日','晚上十点','活动地点','东校园C301']);
  assert.deepEqual(view.sections[1].keyPoints.map(p=>p.text),['11月2日 15:00-16:30','东校园C301']);
  assert.equal(view.sections[4].keyPoints.find(p=>p.text.startsWith('报名截止'))?.text,'报名截止 十一月一日 晚上十点');
});

test('multiple events keep their own pairs when a Chinese deadline follows',()=>{
  const view=scheduleView(['活动时间','11月2日','15:00-16:30','活动地点','东校园A206','活动时间','11月3日','16:00-17:00','活动地点','南校园B101','报名截止','十一月一日','晚上十点']);
  assert.deepEqual(view.sections[1].keyPoints.map(p=>p.text),['11月2日 15:00-16:30','东校园A206','11月3日 16:00-17:00','南校园B101']);
  assert.equal(view.sections[4].keyPoints.find(p=>p.text.startsWith('报名截止'))?.text,'报名截止 十一月一日 晚上十点');
});

test('a Chinese half-hour deadline time is not truncated',()=>{
  const view=scheduleView(['活动时间','11月2日','15:00-16:30','活动地点','东校园A206','报名截止','十一月一日','下午三点半']);
  assert.deepEqual(view.sections[1].keyPoints.map(p=>p.text),['11月2日 15:00-16:30','东校园A206']);
  assert.equal(view.sections[4].keyPoints.find(p=>p.text.startsWith('报名截止'))?.text,'报名截止 十一月一日 下午三点半');
});

test('a QR validity window keeps its own purpose and its own Chinese time',()=>{
  const view=scheduleView(['活动时间','11月2日','15:00-16:30','活动地点','东校园A206','报名截止','十一月一日','晚上十点','二维码有效期','十一月三日','中午十二点']);
  const texts=view.sections[4].keyPoints.map(p=>p.text);
  assert.ok(texts.includes('报名截止 十一月一日 晚上十点'));
  assert.ok(texts.includes('二维码有效期 十一月三日 中午十二点'));
  assert.ok(!texts.some(t=>t.startsWith('报名截止')&&t.includes('十一月三日')));
});

test('a dated line no section cited stays visible under the schedule, verbatim',()=>{
  const p=payload();
  const line='英语四级口语考试（CET-SET4）：11月21日\n';
  p.body.text='公开活动。11月30日在南校园。\n'+line;
  const activity={...p.activity,uncovered_dates:[{text:line,evidence:[{source_id:'body',excerpt:line}]}]};
  const view=reports.activityPresentation(reports.parseImportReport({...p,activity}));
  const schedule=view.sections[1];
  assert.deepEqual(schedule.supplementaryPoints.map(point=>point.text),[line.trim()],'only the trailing line ending is dropped');
  assert.equal(schedule.supplementaryPoints[0].evidence[0].excerpt,line,'the evidence keeps the original slice');
  assert.match(schedule.keyPointsNote??'',/1 处原文日期未归入栏目，已在下方单独列出/);
  assert.ok(!view.sections[4].supplementaryPoints.length,'it belongs to the schedule only');
});

// Six summary facts plus eight returned dates: the summary bound must never decide whether
// a date the server returned can be read. Both groups are checked point by point.
function scheduleWith(points:string[],extra:string[]) {
  const p=payload();
  p.body.text=['公开活动。','活动安排',...points,...extra].join('\n');
  p.activity.sections=p.activity.sections.map(s=>s.id==='schedule'?{...s,availability:'provided',items:[{text:'活动安排',evidence:[{source_id:'body',excerpt:'活动安排'}]}],key_points:points.map(text=>({text,evidence:[{source_id:'body',excerpt:text}]}))}:s);
  const activity={...p.activity,uncovered_dates:extra.map(text=>({text,evidence:[{source_id:'body',excerpt:text}]}))};
  return reports.activityPresentation(reports.parseImportReport({...p,activity})).sections[1];
}

function assertAllReadable(section:ReturnType<typeof scheduleWith>,points:string[],extra:string[]) {
  const shown=[...section.keyPoints,...section.supplementaryPoints].map(point=>point.text);
  const quotes=reports.sectionEvidence(section).map(quote=>quote.excerpt);
  for(const text of points) {
    assert.ok(section.keyPoints.some(point=>point.text===text),`existing fact kept: ${text}`);
    assert.ok(shown.includes(text));
  }
  for(const text of extra) {
    assert.ok(section.supplementaryPoints.some(point=>point.text===text),`returned date visible: ${text}`);
    assert.ok(shown.includes(text),`returned date rendered: ${text}`);
    assert.ok(quotes.includes(text),`returned date evidence disclosed: ${text}`);
  }
  assert.equal(section.supplementaryPoints.length,extra.length,'no returned date is dropped');
  assert.match(section.keyPointsNote??'',new RegExp(`另有 ${extra.length} 处原文日期未归入栏目`),'the count matches what is displayed');
}

test('six existing facts plus two returned dates stay all readable',()=>{
  const points=['11月2日 15:00-16:30','东校园A206','11月3日 16:00-17:00','南校园B101','11月4日 09:00-10:00','西校园C202'];
  const extra=['英语四级口语考试（CET-SET4）：11月21日','英语六级口语考试（CET-SET6）：11月22日'];
  const section=scheduleWith(points,extra);
  assertAllReadable(section,points,extra);
  assert.equal(section.keyPoints.length,6,'existing facts are not displaced');
});

test('four existing facts plus four returned dates stay all readable',()=>{
  const points=['11月2日 15:00-16:30','东校园A206','11月3日 16:00-17:00','南校园B101'];
  const extra=['第10场：11月10日','第11场：11月11日','第12场：11月12日','第13场：11月13日'];
  const section=scheduleWith(points,extra);
  assertAllReadable(section,points,extra);
  assert.equal(section.keyPoints.length,4,'existing facts are not displaced');
});

test('an activity without kept dates is presented exactly as before',()=>{
  const view=reports.activityPresentation(reports.parseImportReport(payload()));
  assert.equal(view.sections[1].keyPointsNote,null);
  assert.deepEqual(view.sections[1].supplementaryPoints,[]);
  assert.equal(reports.parseImportReport(payload()).activity?.uncovered_dates,undefined);
});
