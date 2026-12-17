import {parseNotice,parseFacts,type NoticeMeta,type Facts} from './assistant-client.ts';
export {parseFacts};
export type {Facts};
export type DraftTask={title:string;notes:string;due_date:string|null;due_kind:'personal'|'unset'};
export type ActionTask=DraftTask&{id:string;done:boolean;revision:number};
export type ConditionCheck={status:'pass'|'fail'|'unknown';label:string;actual:unknown;expected:unknown;evidence:{notice_id:string;href:string;fingerprint:string;excerpt:string}};
export type ConditionResult={status:'pass'|'fail'|'unknown';checks:ConditionCheck[];warnings:string[];scope:string};
export type ActionDraft={id:string;status:'pending'|'confirmed'|'cancelled';revision:number;title:string;notice_ids:string[];facts:Facts;tasks:DraftTask[];checks:ConditionResult[];sources:NoticeMeta[];expires_at:string;project_id:string|null;blocked_reason?:string|null};
export type Project={id:string;title:string;sources:NoticeMeta[];tasks:ActionTask[]};
export type ProjectSummary={id:string;title:string;sources:NoticeMeta[];task_count:number;done_count:number};
function invalid():never{throw new Error('invalid_action_response');}
function obj(v:unknown):Record<string,unknown>{return v!==null&&typeof v==='object'&&!Array.isArray(v)?v as Record<string,unknown>:invalid();}
function text(v:unknown,n=2000):string{return typeof v==='string'&&[...v].length<=n?v:invalid();}
function integer(v:unknown,min=1,max=1000000):number{return typeof v==='number'&&Number.isSafeInteger(v)&&v>=min&&v<=max?v:invalid();}
function list(v:unknown,max:number):unknown[]{return Array.isArray(v)&&v.length<=max?v:invalid();}
function id(v:unknown):string{return typeof v==='string'&&/^[a-f0-9]{32}$/.test(v)?v:invalid();}
function state(v:unknown):'pass'|'fail'|'unknown'{return ['pass','fail','unknown'].includes(String(v))?v as 'pass'|'fail'|'unknown':invalid();}
function due(v:unknown):string|null{if(v===null)return null;const s=text(v,10);if(!/^\d{4}-\d{2}-\d{2}$/.test(s)||!Number.isFinite(Date.parse(s))||new Date(s+'T00:00:00Z').toISOString().slice(0,10)!==s)invalid();return s;}
function task(value:unknown):DraftTask{const v=obj(value);if(!['personal','unset'].includes(String(v.due_kind)))invalid();return {title:text(v.title,200),notes:text(v.notes),due_date:due(v.due_date),due_kind:v.due_kind as DraftTask['due_kind']};}
export function parseTask(value:unknown):ActionTask{const v=obj(value);if(typeof v.done!=='boolean')invalid();return {...task(v),id:id(v.id),done:v.done,revision:integer(v.revision)};}
export function parseDraft(value:unknown):ActionDraft{
  const v=obj(value);if(!['pending','confirmed','cancelled'].includes(String(v.status)))invalid();
  const sources=list(v.sources,5).map(parseNotice),keys=new Set(sources.map(s=>s.key));
  const notice_ids=list(v.notice_ids,5).map(k=>{const s=text(k,120);if(!keys.has(s))invalid();return s;});
  const checks=list(v.checks,5).map(raw=>{const r=obj(raw);return {status:state(r.status),warnings:list(r.warnings,20).map(x=>text(x)),scope:text(r.scope),checks:list(r.checks,200).map(raw=>{
    const c=obj(raw),e=obj(c.evidence),key=text(e.notice_id,120),source=sources.find(s=>s.key===key);if(!source||e.href!==source.href||e.fingerprint!==source.fingerprint)invalid();
    return {status:state(c.status),label:text(c.label,200),actual:c.actual,expected:c.expected,evidence:{notice_id:key,href:source.href,fingerprint:text(e.fingerprint,64),excerpt:text(e.excerpt,6000)}};
  })};});
  if(v.blocked_reason!==undefined&&v.blocked_reason!==null&&(typeof v.blocked_reason!=='string'||!/^[a-z_]{1,100}$/.test(v.blocked_reason)))invalid();
  return {...(v.blocked_reason===undefined?{}:{blocked_reason:v.blocked_reason as string|null}),id:id(v.id),status:v.status as ActionDraft['status'],revision:integer(v.revision),title:text(v.title,200),notice_ids,facts:parseFacts(v.facts),tasks:list(v.tasks,20).map(task),checks,sources,expires_at:text(v.expires_at,100),project_id:v.project_id===null?null:id(v.project_id)};
}
export function parseProject(value:unknown):Project{const v=obj(value);return {id:id(v.id),title:text(v.title,200),sources:list(v.sources,5).map(parseNotice),tasks:list(v.tasks,20).map(parseTask)};}
export function parseProjectSummary(value:unknown):ProjectSummary{const v=obj(value);return {id:id(v.id),title:text(v.title,200),sources:list(v.sources,5).map(parseNotice),task_count:integer(v.task_count,0,20),done_count:integer(v.done_count,0,20)};}
export function parseDrafts(value:unknown){return {items:list(obj(value).items,100).map(parseDraft)};}
export function parseProjects(value:unknown){return {items:list(obj(value).items,100).map(parseProjectSummary)};}
export function actionMessage(code:string):string{
  if(code==='draft_conditions_changed')return '条件或截止日期状态已变化，请重新生成并核对草稿。';
  return ({authentication_required:'请先登录。',draft_revision_changed:'草稿已被修改，请重新读取再确认。',draft_context_changed:'对话或资料授权已变化，请重新生成并核对草稿。',draft_sources_changed:'原通知已更新，请重新生成并核对草稿。',source_unavailable:'原通知暂不可读取，请稍后核对。',draft_expired:'草稿已过期，请重新生成。',draft_not_pending:'草稿已经确认或取消。',task_revision_changed:'任务已被修改，请重新读取。',action_not_found:'记录不存在或不属于当前账号。',invalid_facts:'条件填写不完整或超出范围，请检查。',invalid_due_date:'请填写有效日期。'} as Record<string,string>)[code]??'操作未完成，未自动重复确认；请重新读取后再试。';
}
export class ActionRequestError extends Error{code:string;constructor(code:string){super(actionMessage(code));this.code=code;}}
export async function actionsRequest(path:string,method='GET',body?:unknown){const response=await fetch('/api/actions/'+path,{method,credentials:'same-origin',cache:'no-store',signal:AbortSignal.timeout(30000),...(body===undefined?{}:{headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})});const value=await response.json();if(!response.ok)throw new ActionRequestError(value?.error?.code??'');return value;}
export async function finishDraft(draft:ActionDraft,action:'confirm'|'cancel',request:typeof actionsRequest=actionsRequest):Promise<{draft:ActionDraft;project:Project|null}>{
  const result=await request('drafts/'+draft.id+'/'+action,'POST',{revision:draft.revision});
  if(action==='cancel')return {draft:parseDraft(result),project:null};
  const project=parseProject(result);
  return {draft:{...draft,status:'confirmed',revision:draft.revision+1,project_id:project.id,blocked_reason:null},project};
}
export function planRecoveryHref(draft:ActionDraft):string{const query=new URLSearchParams({plan:'1'});for(const key of draft.notice_ids)query.append('notice',key);return '/assistant?'+query;}
