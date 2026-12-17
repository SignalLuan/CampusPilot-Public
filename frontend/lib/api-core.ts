import { CATEGORIES, DEADLINE_LABELS, FILTER_CATEGORIES, TEMPORAL_STATUSES, filterQuery, isDateOnly, safeSourceUrl, type Category, type DeadlineKind, type Evidence, type Filters, type TemporalStatus } from "./domain.ts";
import type { ContentSummary, Deadline, DetailResponse, Eligibility, Extraction, ListResponse, Material, NoticeCoverage, NoticeDetails, NotStatedField, Opportunity } from "./types.ts";
import type { CollectedDetail, CollectedNotice, UpdatesResponse } from "./types.ts";
import {parseImportReport} from "./import-report.ts";

export class ApiError extends Error {
  readonly code: "unavailable" | "not_found" | "invalid_response" | "invalid_configuration";
  constructor(code: ApiError["code"]) {
    super(code === "not_found" ? "未找到该公告" : "暂时无法读取公开公告");
    this.name = "ApiError";
    this.code = code;
  }
}

function invalid(): never { throw new ApiError("invalid_response"); }
function object(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : invalid();
}
function text(value: unknown): string { return typeof value === "string" && value.trim().length > 0 ? value : invalid(); }
function nullableText(value: unknown): string | null { return value === null ? null : text(value); }
function bool(value: unknown): boolean { return typeof value === "boolean" ? value : invalid(); }
function number(value: unknown): number { return typeof value === "number" && Number.isFinite(value) && value >= 0 ? value : invalid(); }
function nullableNumber(value: unknown): number | null { return value === null ? null : number(value); }
function array(value: unknown): unknown[] { return Array.isArray(value) ? value : invalid(); }
function oneOf<T extends string>(value: unknown, options: readonly T[]): T { return options.includes(value as T) ? value as T : invalid(); }
// A response from an older server has no primary category; that degrades to 待分类 for this
// one field instead of failing the whole payload. A present but unknown value is invalid.
function primaryCategory(value: unknown) {
  if (value === undefined || value === null) return "unknown" as const;
  return oneOf(value, FILTER_CATEGORIES);
}
function evidence(value: unknown): Evidence[] { return array(value).map((entry) => ({excerpt: text(object(entry).excerpt)})); }
function strings(value: unknown): string[] { return array(value).map(text); }

function parseContentSummary(value: unknown): ContentSummary {
  const summary = object(value);
  return {location:nullableText(summary.location),schedule:nullableText(summary.schedule),capacity:nullableText(summary.capacity)};
}

function parseNoticeDetails(value: unknown, sourceText:string): NoticeDetails | null {
  if (value === null || value === undefined) return null;
  const details = object(value);
  if (details.schema_version !== 1) invalid();
  const sectionIds = new Set<string>();
  const sections = array(details.sections).map((entry) => {
    const section = object(entry);
    const id = text(section.id);
    if (!/^[a-z][a-z0-9-]*$/.test(id) || sectionIds.has(id)) invalid();
    sectionIds.add(id);
    return {id,title:text(section.title),items:array(section.items).map((entry) => {
      const item = object(entry);
      const itemEvidence = evidence(item.evidence);
      if (!itemEvidence.length || itemEvidence.some(({excerpt}) => !sourceText.includes(excerpt))) invalid();
      return {
        title:text(item.title),
        facts:array(item.facts).map((entry) => { const fact = object(entry); return {label:text(fact.label),value:text(fact.value)}; }),
        links:array(item.links).map((entry) => {
          const link = object(entry);
          const url = text(link.url);
          if (!safeSourceUrl(url)) invalid();
          return {label:text(link.label),url};
        }),
        evidence:itemEvidence,
      };
    })};
  });
  const coverage = object(details.coverage);
  return {schema_version:1,summary:parseContentSummary(details.summary),sections,coverage:{
    body_scope:text(coverage.body_scope),unread:strings(coverage.unread),omitted:strings(coverage.omitted),
    not_stated:array(coverage.not_stated).map((field) => oneOf<NotStatedField>(field,["application_deadline","location","capacity","costs","materials","workload"])),
    contact_status:oneOf<NoticeCoverage["contact_status"]>(coverage.contact_status,["published","not_provided","redacted","unknown"]),
  }};
}

function envelope(value: Record<string, unknown>): {as_of:string; data_mode:"reviewed_public_samples"} {
  const asOf = text(value.as_of);
  if (!isDateOnly(asOf) || value.data_mode !== "reviewed_public_samples") invalid();
  return {as_of:asOf, data_mode:"reviewed_public_samples"};
}

function parseItem(value: unknown): Opportunity {
  const item = object(value);
  return {
    id:text(item.id), title:text(item.title), category:oneOf<Category>(item.category, CATEGORIES),
    publisher:nullableText(item.publisher), location:nullableText(item.location), published_date:nullableText(item.published_date),
    application_deadline:nullableText(item.application_deadline), event_start_date:nullableText(item.event_start_date), event_end_date:nullableText(item.event_end_date),
    deadline_conflict:item.deadline_conflict === undefined ? false : bool(item.deadline_conflict),
    temporal_status:oneOf<TemporalStatus>(item.temporal_status, TEMPORAL_STATUSES), source_url:text(item.source_url),
    annotation_status:oneOf(item.annotation_status, ["reference_reviewed"] as const), primary_category:primaryCategory(item.primary_category), model_tested:bool(item.model_tested), manual_review_required:bool(item.manual_review_required),
    content_summary:item.content_summary === null || item.content_summary === undefined ? null : parseContentSummary(item.content_summary),
  };
}

function parseDeadline(value: unknown): Deadline {
  const item = object(value);
  return {kind:oneOf<DeadlineKind>(item.kind, Object.keys(DEADLINE_LABELS) as DeadlineKind[]), raw_text:text(item.raw_text),
    date:nullableText(item.date), normalized_at:nullableText(item.normalized_at), timezone:nullableText(item.timezone),
    timezone_basis:text(item.timezone_basis), applies_to:nullableText(item.applies_to), evidence:evidence(item.evidence)};
}
function parseEligibility(value: unknown): Eligibility {
  const item = object(value);
  return {source_number:nullableNumber(item.source_number), field:text(item.field), raw_requirement:text(item.raw_requirement),
    interpretation:nullableText(item.interpretation), assessment:text(item.assessment), evidence:evidence(item.evidence)};
}
function parseMaterial(value: unknown): Material {
  const item = object(value);
  return {name:text(item.name), raw_requirement:text(item.raw_requirement), count:nullableNumber(item.count),
    signature:nullableText(item.signature), certification:nullableText(item.certification), accepted_examples:strings(item.accepted_examples),
    mandatory_for_all_applicants:item.mandatory_for_all_applicants === null ? null : bool(item.mandatory_for_all_applicants),
    note:nullableText(item.note), evidence:evidence(item.evidence)};
}

function parseExtraction(value: unknown): Extraction {
  const item = object(value);
  const capacity = object(item.capacity);
  const event = object(item.event_period);
  const admission = object(item.admission_announcement);
  const application = object(item.application);
  const costs = object(item.costs);
  const contact = object(item.contact);
  return {
    title:nullableText(item.title), publisher:nullableText(item.publisher), category_label:oneOf<Category>(item.category_label, CATEGORIES),
    published_date:nullableText(item.published_date), published_at:nullableText(item.published_at), location:nullableText(item.location),
    capacity:{maximum:nullableNumber(capacity.maximum),guaranteed_places:nullableNumber(capacity.guaranteed_places),evidence:evidence(capacity.evidence)},
    deadlines:array(item.deadlines).map(parseDeadline),
    event_period:{start_date:nullableText(event.start_date),end_date:nullableText(event.end_date),start_at:nullableText(event.start_at),end_at:nullableText(event.end_at),timezone:nullableText(event.timezone),timezone_basis:text(event.timezone_basis),evidence:evidence(event.evidence)},
    admission_announcement:{raw_text:nullableText(admission.raw_text),normalized_at:nullableText(admission.normalized_at),timezone:nullableText(admission.timezone),timezone_basis:text(admission.timezone_basis),evidence:evidence(admission.evidence)},
    eligibility:array(item.eligibility).map(parseEligibility), required_materials:array(item.required_materials).map(parseMaterial), other_listed_materials:array(item.other_listed_materials).map(parseMaterial),
    application:{questionnaire_url:nullableText(application.questionnaire_url),questionnaire_specific_deadline:nullableText(application.questionnaire_specific_deadline),email:nullableText(application.email),application_form_pdf:nullableText(application.application_form_pdf),evidence_bundle_pdf:nullableText(application.evidence_bundle_pdf),evidence_bundle_max_size_raw:nullableText(application.evidence_bundle_max_size_raw),evidence_bundle_max_bytes:nullableNumber(application.evidence_bundle_max_bytes),application_form_filename_template:nullableText(application.application_form_filename_template),evidence_bundle_filename_template:nullableText(application.evidence_bundle_filename_template),email_subject_template:nullableText(application.email_subject_template),evidence:evidence(application.evidence)},
    costs:{provided:nullableText(costs.provided),self_paid:nullableText(costs.self_paid),application_fee:nullableText(costs.application_fee),evidence:evidence(costs.evidence)},
    contact:{name:nullableText(contact.name),phone:nullableText(contact.phone),email:nullableText(contact.email),evidence:evidence(contact.evidence)},
    workload_estimate_hours:nullableNumber(item.workload_estimate_hours),review_notes:strings(item.review_notes),
  };
}

export function parseListResponse(value: unknown): ListResponse {
  const payload = object(value);
  const items = array(payload.items).map(parseItem);
  const total = number(payload.total);
  if (!Number.isInteger(total) || total !== items.length) invalid();
  return {...envelope(payload), items, total};
}

export function parseDetailResponse(value: unknown): DetailResponse {
  const payload = object(value);
  const source = object(payload.source);
  const sourceText = text(source.text);
  let inspection = null;
  if(source.inspection !== null && source.inspection !== undefined) {
    try {inspection = parseImportReport(source.inspection);} catch {invalid();}
  }
  return {...envelope(payload), item:parseItem(payload.item), extraction:parseExtraction(payload.extraction),
    source:{url:text(source.url),published_date:nullableText(source.published_date),text:sourceText,inspection},
    notice_details:parseNoticeDetails(payload.notice_details,sourceText)};
}

export function parseUpdate(value:unknown):CollectedNotice {
  const item=object(value);
  const url=text(item.url), id=text(item.id), core=bool(item.core_passed);
  if(!safeSourceUrl(url) || !/^[a-f0-9]{32}$/.test(id)) invalid();
  const deadlines=array(item.deadlines).map(parseDeadline);
  const rawEvent=item.event_period===null ? null : object(item.event_period);
  const event=rawEvent===null ? null : {
    start_date:nullableText(rawEvent.start_date),end_date:nullableText(rawEvent.end_date),start_at:nullableText(rawEvent.start_at),end_at:nullableText(rawEvent.end_at),
    timezone:nullableText(rawEvent.timezone),timezone_basis:text(rawEvent.timezone_basis),evidence:evidence(rawEvent.evidence),
  };
  const location=nullableText(item.location);
  if(!core && (location!==null || deadlines.length || event!==null)) invalid();
  const revision=number(item.revision); if(!Number.isInteger(revision) || revision<1) invalid();
  return {id,url,title:text(item.title),publisher:text(item.publisher),published_date:nullableText(item.published_date),primary_category:primaryCategory(item.primary_category),
    ...(item.body_text_available==null?{}:{body_text_available:bool(item.body_text_available)}),
    report_id:item.report_id==null?null:text(item.report_id),processing_reason:item.processing_reason==null?null:text(item.processing_reason),queue_position:item.queue_position==null?null:number(item.queue_position),
    schedule_preview:item.schedule_preview==null?[]:strings(item.schedule_preview),
    status:oneOf<CollectedNotice["status"]>(item.status,["queued","extracting","validated","needs_review","failed","interrupted"]),revision,
    first_seen:text(item.first_seen),updated_at:text(item.updated_at),core_passed:core,location,deadlines,event_period:event,
    human_review_status:oneOf(item.human_review_status,["pending"] as const),coverage:oneOf(item.coverage,["web_body_only"] as const),
    unread_resources:array(item.unread_resources).map(entry=>({url:nullableText(object(entry).url)}))};
}

export function parseCollectedDetail(value:unknown):CollectedDetail {
  const item=object(value);
  return {...parseUpdate(item),source_text:text(item.source_text),eligibility:array(item.eligibility).map(parseEligibility),review_notes:strings(item.review_notes),report:item.report==null?null:parseImportReport(item.report)};
}

export function parseUpdatesResponse(value:unknown):UpdatesResponse {
  const data=object(value);
  if(data.mode!=="automatically_collected") invalid();
  const items=array(data.items).map(parseUpdate), total=number(data.total);
  let pagination:UpdatesResponse['pagination'];
  if(data.pagination!==undefined){
    const page=object(data.pagination);
    pagination={offset:number(page.offset),limit:number(page.limit),total:number(page.total),has_more:bool(page.has_more)};
    const {offset,limit,total:fullTotal,has_more:more}=pagination;
    if(![offset,limit,fullTotal,total].every(Number.isInteger)||limit<1||limit>200||items.length>limit||offset+items.length>fullTotal||more!==(offset+items.length<fullTotal)||(more&&!items.length)||(total!==fullTotal&&total!==items.length)) invalid();
  } else if(!Number.isInteger(total)||total!==items.length) invalid();
  const state=object(data.state), schedule=object(data.schedule);
  const processing=state.processing==null?null:object(state.processing);
  return {mode:"automatically_collected",items,total,...(pagination?{pagination}:{}),schedule:{interval_seconds:number(schedule.interval_seconds),daily_call_limit:nullableNumber(schedule.daily_call_limit)},state:{
    processing:processing?{running:bool(processing.running),queued:number(processing.queued),analyzing:bool(processing.analyzing),paused:processing.paused===undefined?false:bool(processing.paused),reason:processing.reason==null?null:text(processing.reason)}:{running:false,queued:0,analyzing:false,paused:false,reason:null},
    paid_paused:bool(state.paid_paused),live_enabled:bool(state.live_enabled),watch_enabled:bool(state.watch_enabled),heartbeat:nullableText(state.heartbeat),
    unread_candidates:number(state.unread_candidates),failed_candidates:number(state.failed_candidates),skipped_candidates:state.skipped_candidates===undefined?0:number(state.skipped_candidates),sources:array(state.sources).map(entry=>{
      const source=object(entry),url=text(source.url);if(!safeSourceUrl(url)) invalid();
      return {id:text(source.id),name:text(source.name),url,last_checked:nullableText(source.last_checked),next_check:nullableText(source.next_check),error_code:nullableText(source.error_code),article_count:source.article_count===undefined?undefined:number(source.article_count),failed_candidates:source.failed_candidates===undefined?undefined:number(source.failed_candidates),skipped_candidates:source.skipped_candidates===undefined?undefined:number(source.skipped_candidates),failed_articles:source.failed_articles===undefined?[]:array(source.failed_articles).slice(0,5).map(value=>{const failed=object(value),url=text(failed.url);if(!safeSourceUrl(url))invalid();return {url,error_code:text(failed.error_code)};})};
    })}};
}

export function resolveApiBaseUrl(configured: string | undefined): string {
  try {
    const value = configured ?? "http://127.0.0.1:8000";
    if (/[\u0000-\u0020\u007f\\]/.test(value)) throw new Error();
    const url = new URL(value);
    if (url.protocol !== "http:" || !["127.0.0.1", "localhost", "[::1]"].includes(url.hostname) || url.username || url.password || url.pathname !== "/" || url.search || url.hash) throw new Error();
    return url.origin;
  } catch {
    throw new ApiError("invalid_configuration");
  }
}

type Fetcher = (input: string | URL | Request, init?: RequestInit) => Promise<Response>;
export function createApiClient(configured?: string, fetcher: Fetcher = fetch) {
  const base = resolveApiBaseUrl(configured);
  async function request(path: string, paginationBudget?:{deadline:number;bytes:number}): Promise<unknown> {
    try {
      const remaining=paginationBudget?paginationBudget.deadline-Date.now():8000;
      if(remaining<=0) throw new ApiError('unavailable');
      const response = await fetcher(new URL(path, base), {cache:"no-store", headers:{Accept:"application/json"}, signal:AbortSignal.timeout(Math.min(8000,remaining)), redirect:"error"});
      if (response.status === 404) throw new ApiError("not_found");
      if (!response.ok) throw new ApiError("unavailable");
      if(paginationBudget){
        if(Number(response.headers.get('content-length'))>8*1024*1024) invalid();
        const reader=response.body?.getReader();if(!reader) invalid();
        const decoder=new TextDecoder();let body='',bytes=0;
        try{
          while(true){
            const chunk=await reader.read();if(chunk.done)break;
            bytes+=chunk.value.byteLength;paginationBudget.bytes+=chunk.value.byteLength;
            if(bytes>8*1024*1024||paginationBudget.bytes>32*1024*1024||Date.now()>paginationBudget.deadline) invalid();
            body+=decoder.decode(chunk.value,{stream:true});
          }
          body+=decoder.decode();
          return JSON.parse(body);
        } catch(error){
          void reader.cancel().catch(()=>{});
          throw error;
        } finally{reader.releaseLock();}
      }
      return await response.json();
    } catch (error) {
      if (error instanceof ApiError) throw error;
      throw new ApiError("unavailable");
    }
  }
  return {
    async updates(){
      const budget={deadline:Date.now()+30000,bytes:0};
      const first=parseUpdatesResponse(await request('/api/v1/updates?offset=0&limit=200',budget));
      if(!first.pagination)return first;
      const total=first.pagination.total, items:CollectedNotice[]=[], seen=new Set<string>();
      let page=first;
      for(let count=0;count<50;count++){
        if(total>10000||!page.pagination||page.pagination.offset!==items.length||page.pagination.total!==total) invalid();
        for(const item of page.items){if(seen.has(item.id))invalid();seen.add(item.id);items.push(item);}
        if(!page.pagination.has_more)return {...first,items,total,pagination:{offset:0,limit:200,total,has_more:false}};
        if(count===49) invalid();
        page=parseUpdatesResponse(await request(`/api/v1/updates?offset=${items.length}&limit=200`,budget));
      }
      return invalid();
    },
    async collected(id:string){
      if(!/^[a-f0-9]{32}$/.test(id)) throw new ApiError("not_found");
      return parseCollectedDetail(await request(`/api/v1/updates/${id}`));
    },
    async list(filters: Filters) {
      const query = filterQuery(filters);
      return parseListResponse(await request(`/api/v1/opportunities${query ? `?${query}` : ""}`));
    },
    async detail(id: string) {
      if (!id || id.length > 200) throw new ApiError("not_found");
      return parseDetailResponse(await request(`/api/v1/opportunities/${encodeURIComponent(id)}`));
    },
  };
}
