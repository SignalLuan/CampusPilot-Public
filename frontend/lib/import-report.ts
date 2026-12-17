import {isDateOnly} from "./domain.ts";
import {fragmentsNote,groupActivityItems} from "./activity-readability.ts";
export type DateClaim = {kind:string;label:string;raw_text:string;date:string|null;source_url:string;resource_id:string|null;source_location:string};
export type ImportResource = {id:string;url:string;kind:string;scope:"body"|"attachment"|"page";parent_id:string|null;archive_member:string|null;read_state:"discovered"|"fetched"|"text_extracted"|"reviewed"|"decorative"|"not_relevant"|"failed"|"blocked"|"unsupported";sha256:string|null;text_excerpt:string|null;read_scope:string;gap:string|null;review_method:string|null;pages_total:number|null;pages_read:number|null;ocr_text:string|null;content_role:"text"|"decoration"|"unknown"};
export const ACTIVITY_SECTIONS = {overview:"活动概况",schedule:"时间与地点",eligibility:"参与条件",materials:"申请材料",application:"报名流程",costs:"费用与奖励",contact:"联系方式",rules:"规则与安排"} as const;
export type ActivityEvidence = {source_id:string;excerpt:string};
export type ActivityPoint = {text:string;evidence:ActivityEvidence[]};
export type ActivitySection = {id:keyof typeof ACTIVITY_SECTIONS;title:string;availability:"provided"|"not_stated"|"needs_review";items:ActivityPoint[];key_points?:ActivityPoint[]};
export type ImportActivity = {status:"ready"|"failed"|"unavailable"|"pending";title:string|null;summary:string|null;sections:ActivitySection[];warnings:string[];method:"deepseek"|null;uncovered_dates?:ActivityPoint[]};
export type ImportReport = {
  origin?:"manual"|"automatic";
  schema_version:1;id:string;status:"queued"|"running"|"finished"|"failed"|"interrupted";source_url:string;created_at:string;updated_at:string;
  classification:"opportunity_notice"|"historical_report"|"opening_information"|"information_notice"|"unknown";
  body:{status:"unread"|"read"|"failed"|"blocked";text:string;sha256:string|null;selector:string|null;reason:string|null;acquisition_method:"bounded_http"|"automated_public_browser"|null;title:string|null;author:string|null;published_at:string|null};
  resources:ImportResource[];gaps:{resource_id:string|null;code:string;description:string}[];date_claims:DateClaim[];
  date_conflicts:{kind:string;label:string;claims:DateClaim[];explanation:string}[];
  coverage_status:"body_unavailable"|"needs_review"|"reviewed_scope";full_read_verified:false;notes:string[];activity:ImportActivity|null;
};
function invalid():never {throw new Error("无法读取导入报告，请重试。");}
function obj(v:unknown):Record<string,unknown> {return v !== null && typeof v === "object" && !Array.isArray(v) ? v as Record<string,unknown> : invalid();}
function str(v:unknown):string {return typeof v === "string" ? v : invalid();}
function nullable(v:unknown):string|null {return v === null ? null : str(v);}
function arr(v:unknown):unknown[] {return Array.isArray(v) ? v : invalid();}
function choice<T extends string>(v:unknown,options:readonly T[]):T {return options.includes(v as T) ? v as T : invalid();}
function count(v:unknown):number|null {return v === null ? null : typeof v === "number" && Number.isSafeInteger(v) && v >= 0 ? v : invalid();}
function claim(value:unknown):DateClaim {
  const v=obj(value), date=nullable(v.date);
  if (date !== null && !isDateOnly(date)) invalid();
  return {kind:str(v.kind),label:str(v.label),raw_text:str(v.raw_text),date,source_url:str(v.source_url),resource_id:nullable(v.resource_id),source_location:str(v.source_location)};
}
function activity(value:unknown,bodyText:string,resources:ImportResource[]):ImportActivity|null {
  if(value == null) return null;
  const a=obj(value),seen=new Set<string>();
  const parseItems=(value:unknown,brief=false)=>arr(value).map(value=>{
    const item=obj(value),text=str(item.text);
    if(!text.trim()) invalid();
    if(brief&&(text.length>180||text.includes('\n')))invalid();
    const evidence=arr(item.evidence).map(value=>{
      const e=obj(value),source_id=str(e.source_id),excerpt=str(e.excerpt);
      const resource=resources.find(r=>r.id===source_id);
      const sources=source_id === "body" ? [bodyText] : resource ? [resource.ocr_text,resource.text_excerpt] : [];
      if(!excerpt.trim() || !sources.some(text=>text?.includes(excerpt))) invalid();
      return {source_id,excerpt};
    });
    if(!evidence.length) invalid();
    return {text,evidence};
  });
  const sections=arr(a.sections).map(value=>{
    const s=obj(value),id=choice(s.id,Object.keys(ACTIVITY_SECTIONS) as (keyof typeof ACTIVITY_SECTIONS)[]);
    if(seen.has(id)) invalid();seen.add(id);
    const availability=choice(s.availability,["provided","not_stated","needs_review"]);
    const items=parseItems(s.items);
    const points=s.key_points==null?null:parseItems(s.key_points,true);
    if(points&&points.length>(id==='overview'?1:id==='schedule'?6:3))invalid();
    if((availability === "provided" && !items.length) || (availability === "not_stated" && items.length)) invalid();
    return {id,title:str(s.title),availability,items,...(points===null?{}:{key_points:points})};
  });
  if(seen.size !== Object.keys(ACTIVITY_SECTIONS).length) invalid();
  // Dated source lines the report never cited; kept verbatim by the server, never inferred.
  const uncovered=a.uncovered_dates==null?[]:parseItems(a.uncovered_dates);
  if(uncovered.length>6) invalid();
  return {status:choice(a.status,["ready","failed","unavailable","pending"]),title:nullable(a.title),summary:nullable(a.summary),sections,warnings:arr(a.warnings).map(str),method:a.method===null ? null : choice<"deepseek">(a.method,["deepseek"]),...(uncovered.length?{uncovered_dates:uncovered}:{})};
}
export function parseImportReport(value:unknown):ImportReport {
  const v=obj(value), b=obj(v.body);
  if(v.schema_version !== 1 || v.full_read_verified !== false || !isImportId(v.id)) invalid();
  const resources:ImportResource[]=arr(v.resources).map(value => {const r=obj(value);return {id:str(r.id),url:str(r.url),kind:str(r.kind),scope:choice(r.scope,["body","attachment","page"]),parent_id:nullable(r.parent_id),archive_member:nullable(r.archive_member),read_state:choice(r.read_state,["discovered","fetched","text_extracted","reviewed","decorative","not_relevant","failed","blocked","unsupported"]),sha256:nullable(r.sha256),text_excerpt:nullable(r.text_excerpt),read_scope:str(r.read_scope),gap:nullable(r.gap),review_method:nullable(r.review_method),pages_total:count(r.pages_total),pages_read:count(r.pages_read),ocr_text:r.ocr_text == null ? null : str(r.ocr_text),content_role:r.content_role == null ? "unknown" : choice(r.content_role,["text","decoration","unknown"])};});
  return {schema_version:1,id:v.id,...(v.origin==null?{}:{origin:choice<"manual"|"automatic">(v.origin,['manual','automatic'])}),status:choice(v.status,["queued","running","finished","failed","interrupted"]),source_url:str(v.source_url),created_at:str(v.created_at),updated_at:str(v.updated_at),classification:choice(v.classification,["opportunity_notice","historical_report","opening_information","information_notice","unknown"]),activity:activity(v.activity,str(b.text),resources),
    body:{status:choice(b.status,["unread","read","failed","blocked"]),text:str(b.text),sha256:nullable(b.sha256),selector:nullable(b.selector),reason:nullable(b.reason),acquisition_method:b.acquisition_method == null ? null : choice<"bounded_http"|"automated_public_browser">(b.acquisition_method,["bounded_http","automated_public_browser"]),title:b.title == null ? null : str(b.title),author:b.author == null ? null : str(b.author),published_at:b.published_at == null ? null : str(b.published_at)},
    resources,
    gaps:arr(v.gaps).map(value=>{const g=obj(value);return {resource_id:nullable(g.resource_id),code:str(g.code),description:str(g.description)};}),
    date_claims:arr(v.date_claims).map(claim),date_conflicts:arr(v.date_conflicts).map(value=>{const c=obj(value);return {kind:str(c.kind),label:str(c.label),claims:arr(c.claims).map(claim),explanation:str(c.explanation)};}),
    coverage_status:choice(v.coverage_status,["body_unavailable","needs_review","reviewed_scope"]),full_read_verified:false,notes:arr(v.notes).map(str)};
}
export function importPresentation(report:ImportReport) {
  const isPageLink=(r:ImportResource)=>r.scope === "page" && r.kind === "link";
  const isImage=(r:ImportResource)=>r.kind === "image";
  const isDecoration=(r:ImportResource)=>r.content_role === "decoration" || r.read_state === "decorative";
  const textImage=(r:ImportResource)=>isImage(r) && !isDecoration(r) && Boolean(r.ocr_text?.trim());
  const resourceNames=Object.fromEntries(report.resources.map(resource=>{
    let name=resource.archive_member;
    if(!name) {
      try {const url=new URL(resource.url);name=decodeURIComponent(url.pathname.split("/").filter(Boolean).at(-1)??url.hostname);} catch {name="公开资源";}
    }
    return [resource.id,resource.kind === "video" ? "视频（前往原文查看）" : name];
  }));
  return {resourceGroups:{primary:report.resources.filter(r=>!isPageLink(r) && !isImage(r)),pageLinks:report.resources.filter(isPageLink),textImages:report.resources.filter(textImage),decorations:report.resources.filter(r=>isImage(r) && isDecoration(r)),unknownImages:report.resources.filter(r=>isImage(r) && !isDecoration(r) && !textImage(r))},resourceNames,
    classification:{opportunity_notice:"机会公告",historical_report:"历史报道 · 不据此判断可报名",opening_information:"开放资讯 · 使用安排",information_notice:"校园资讯",unknown:"待分类"}[report.classification],
    coverage:report.body.status !== "read" ? "正文不可用" : {body_unavailable:"正文不可用",needs_review:"仍有内容待核读",reviewed_scope:"已核对登记范围"}[report.coverage_status],
    boundary:"尚未证明全部读完；下载、文字提取与逐项核读分别记录。",
    status:{queued:"已排队",running:"正在读取与检查",finished:"本次检查已结束",failed:"导入失败 · 读取未完成",interrupted:"任务已中断 · 读取未完成"}[report.status],
    poll:report.status === "queued" || report.status === "running"};
}
export function activityPresentation(report:ImportReport) {
  const a=report.activity;
  const schedule=separateSchedule(a?.sections.find(s=>s.id==='schedule')?.items??[]);
  const opening=report.classification==="opening_information";
  const news=report.classification==="information_notice";
  const labels:Record<string,string>=opening?{overview:"开放概况",schedule:"开放时间与地点",eligibility:"适用对象",materials:"相关材料",application:"使用与预约",rules:"开放规则与安排"}:news?{overview:"资讯概况",schedule:"相关时间与地点",eligibility:"适用对象",materials:"相关材料",application:"办理与参与方式",costs:"费用与权益",rules:"相关说明"}:{};
  const status=a ? news?{ready:"资讯已整理 · 待复核",failed:"资讯整理失败",unavailable:"资讯暂不可用",pending:"资讯正在整理"}[a.status]:{ready:"活动信息已整理 · 待复核",failed:"活动信息整理失败",unavailable:"活动信息暂不可用",pending:"活动信息正在整理"}[a.status] : "尚未生成活动信息报告";
  return {status,title:report.body.title ?? a?.title ?? "活动信息报告",summary:a?.summary ?? null,
    boundary:opening?"AI 辅助整理，待复核；请结合原公告确认开放与使用安排。":news?"AI 辅助整理，待复核；校园资讯仅供了解，请结合原文确认具体内容。":"AI 辅助整理，待复核；请结合原公告确认参与条件与报名状态。",
    sections:(Object.keys(ACTIVITY_SECTIONS) as (keyof typeof ACTIVITY_SECTIONS)[]).map(id=>{
      const s=a?.sections.find(section=>section.id===id);
      const rawItems=id==='schedule'?schedule.events:s?.items??[];
      // Sections without a validated summary are regrouped from the stored fragments, so
      // one long semicolon-joined paragraph becomes readable items.
      const grouped=id==='overview'||id==='schedule'||rawItems.length===0?null:groupActivityItems(rawItems);
      const fallback=grouped?grouped.entries:legacyKeyPoints(id,rawItems,report);
      const combinedSchedule=id==='schedule'&&s?.key_points?.length===1&&fallback.length===2&&s.items.some(item=>/^(?:活动|讲座|会议|培训|比赛)?地点[:：]?$/.test(item.text.trim()));
      let keyPoints=combinedSchedule?fallback:s?.key_points?.length?s.key_points:fallback;
      // Dated lines no section cited are presented as their own block, outside the six-item
      // bound the summary already accepts: that bound must never decide whether a returned
      // date is visible. Only the trailing line ending is dropped for display; the evidence
      // keeps the original slice.
      const uncovered=id==='schedule'?(a?.uncovered_dates??[]):[];
      const supplementaryPoints=uncovered.map(point=>({...point,text:point.text.trim()}));
      if(id==='application'){
        for(const extra of schedule.deadlines){
          const digits=(text:string)=>(text.match(/\d+/g)??[]).map(n=>String(Number(n)));
          const values=digits(extra.text),kind=/有效期|二维码/.test(extra.text)?'有效':'截止';
          if(!keyPoints.some(p=>p.text.replace(/\s/g,'').includes(extra.text.replace(/\s/g,''))||values.length>0&&p.text.includes(kind)&&values.every(n=>digits(p.text).includes(n))))keyPoints=[...keyPoints,extra];
        }
      }
      const keyPointsNote=supplementaryPoints.length?`另有 ${supplementaryPoints.length} 处原文日期未归入栏目，已在下方单独列出。`:grouped&&!s?.key_points?.length&&grouped.mode==='fragments'?fragmentsNote(grouped.entries.length):null;
      return {id,title:labels[id]??ACTIVITY_SECTIONS[id],availability:s?.availability ?? "needs_review",availabilityLabel:s ? {provided:"已整理来源信息",not_stated:"已读来源未提供",needs_review:"待核对原文"}[s.availability] : "待核对原文",items:s?.items ?? [],keyPoints,keyPointsNote,supplementaryPoints};
    }).filter(section=>!news||section.keyPoints.length>0||section.supplementaryPoints.length>0)};
}
// Every quote a section renders, deduplicated. Supplementary dates carry their own evidence,
// so it has to reach the same disclosure the summary facts use.
export function sectionEvidence(section:{items:ActivityPoint[];keyPoints:ActivityPoint[];supplementaryPoints:ActivityPoint[]}) {
  return Array.from(new Map([...section.items,...section.keyPoints,...section.supplementaryPoints].flatMap(item=>item.evidence).map(e=>[JSON.stringify([e.source_id,e.excerpt]),e])).values());
}
function separateSchedule(items:ActivityPoint[]) {
  const events:ActivityPoint[]=[],deadlines:ActivityPoint[]=[];
  const date=/\d{1,2}\s*月\s*\d{1,2}|\d{4}[-/]\d{1,2}[-/]\d{1,2}/;
  const clock=/\d{1,2}[:：]\d{2}|[上下]午.*[点时]|^\d{1,2}[点时]/;
  // Bounded Chinese forms. They only decide whether a value still belongs to the deadline
  // block that precedes it; no digit is converted and no date is inferred.
  const cnNum="[〇零一二三四五六七八九十百两0-9]{1,3}";
  const cnDate=new RegExp(`${cnNum}\\s*月\\s*${cnNum}\\s*[日号]`);
  const cnClock=new RegExp(`(?:凌晨|早上|上午|中午|下午|晚上|晚间)?\\s*${cnNum}\\s*[点时](?:\\s*(?:${cnNum}\\s*分|半|整))?`);
  const isDate=(text:string)=>date.test(text)||cnDate.test(text);
  const isClock=(text:string)=>clock.test(text)||cnClock.test(text);
  for(let i=0;i<items.length;i++){
    const item=items[i];
    if(!/截止|有效期/.test(item.text)){events.push(item);continue;}
    const block=[item];let hasDate=isDate(item.text),hasClock=isClock(item.text);
    while(i+1<items.length){
      const next=items[i+1],text=next.text.trim();
      if(/截止|有效期|^(?:活动|讲座|会议|培训|比赛)?(?:时间|地点|日期|方式)[:：]?$/.test(text))break;
      const nextDate=isDate(text),nextClock=isClock(text);
      if(!hasDate&&nextDate||!hasClock&&nextClock&&!nextDate){block.push(next);i++;hasDate ||= nextDate;hasClock ||= nextClock;}else break;
    }
    deadlines.push({text:block.map(p=>p.text.trim()).join(' '),evidence:block.flatMap(p=>p.evidence)});
  }
  return {events,deadlines};
}
function legacyKeyPoints(id:string,items:ActivityPoint[],report:ImportReport):ActivityPoint[] {
  if(!items.length)return [];
  const evidence=items.flatMap(item=>item.evidence);
  if(id==='overview')return [{text:report.activity?.summary??report.body.title??items.map(item=>item.text.trim()).join('，'),evidence}];
  if(id==='schedule'){
    const empty=()=>({time:[] as string[],place:[] as string[],mode:[] as string[],other:[] as string[]});
    const events=[empty()];let grouped=events[0];
    let group:keyof typeof grouped='other';
    for(const item of items){const text=item.text.trim();
      if(/截止|有效期/.test(text))continue;
      if(/^(?:活动|讲座|会议|培训|比赛)?(?:时间|日期)[:：]?$/.test(text)){
        if(grouped.time.length&&grouped.place.length){grouped=empty();events.push(grouped);}
        group='time';continue;
      }
      if(/^(?:活动|讲座|会议|培训|比赛)?地点[:：]?$/.test(text)){group='place';continue;}
      if(/^(?:活动|讲座|会议|培训|比赛)?(?:方式|形式)[:：]?$/.test(text)){group='mode';continue;}
      grouped[group].push(text);
    }
    // Ambiguous repeated dates without event delimiters stay in original order.
    const ambiguous=events.some(event=>event.time.filter(text=>/\d+月\d+[日号]/.test(text)).length>1||event.place.filter(text=>/校区|校园/.test(text)).length>1);
    const lines=ambiguous?[items.filter(p=>!/截止|有效期/.test(p.text)).map(p=>p.text.trim()).join('；')]:events.flatMap(event=>[event.time.join(' '),[event.place.join(''),event.mode.join('')].filter(Boolean).join(' · '),event.other.join('；')].filter(Boolean));
    return lines.map(text=>({text,evidence}));
  }
  return groupActivityItems(items).entries;
}
export function activityEvidenceSource(report:ImportReport,evidence:ActivityEvidence) {
  if(evidence.source_id === "body") return {label:"公告正文",url:report.source_url};
  const resource=report.resources.find(r=>r.id===evidence.source_id);
  return {label:resource ? importPresentation(report).resourceNames[resource.id] : "来源待核对",url:resource?.url ?? null};
}
export function resourceStateLabel(state:ImportResource["read_state"]) {
  return {discovered:"已发现 · 尚未读取",fetched:"已下载 · 未核读",text_extracted:"已提取文字 · 未全部核读",reviewed:"已核读登记范围",decorative:"已核为装饰内容",not_relevant:"已核为无关内容",failed:"读取失败",blocked:"读取受阻",unsupported:"格式不支持"}[state];
}
export function isImportId(value:unknown):value is string {return typeof value === "string" && /^[a-f0-9]{32}$/.test(value);}
