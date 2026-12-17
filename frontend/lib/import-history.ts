import {isImportId,type ImportReport,type ImportActivity} from './import-report.ts';
import {safeSourceUrl} from './domain.ts';
import {ImportRequestError,type ImportFetcher} from './import-client.ts';
export type ImportHistoryItem={id:string;source_url:string;title:string|null;status:ImportReport['status'];activity_status:ImportActivity['status']|null;created_at:string;updated_at:string};
export type ImportHistoryPage={items:ImportHistoryItem[];total:number;offset:number;limit:number};
const statuses=['queued','running','finished','failed','interrupted'] as const;
const activityStatuses=['ready','failed','unavailable','pending'] as const;
function invalid():never{throw new Error('无法读取导入记录列表，请重试。');}
function object(value:unknown):Record<string,unknown>{return value&&typeof value==='object'&&!Array.isArray(value)?value as Record<string,unknown>:invalid();}
function count(value:unknown,max:number,min=0):number{return typeof value==='number'&&Number.isSafeInteger(value)&&value>=min&&value<=max?value:invalid();}
function timestamp(value:unknown):string{return typeof value==='string'&&value.length<=128&&Number.isFinite(Date.parse(value))?value:invalid();}
export function parseImportHistory(input:unknown):ImportHistoryPage{
  const value=object(input),total=count(value.total,2000),offset=count(value.offset,2000),limit=count(value.limit,50,1);
  if(!Array.isArray(value.items)||value.items.length>limit||value.items.length!==Math.min(limit,Math.max(0,total-offset)))invalid();
  const seen=new Set<string>();
  const items=value.items.map(raw=>{
    const item=object(raw);
    if(typeof item.id!=='string'||!isImportId(item.id)||seen.has(item.id)||typeof item.source_url!=='string'||item.source_url.length>4096||!safeSourceUrl(item.source_url)||!item.source_url.startsWith('https://'))invalid();
    seen.add(item.id);
    if(item.title!==null&&(typeof item.title!=='string'||item.title.length>500))invalid();
    if(!statuses.includes(item.status as ImportReport['status'])||(item.activity_status!==null&&!activityStatuses.includes(item.activity_status as ImportActivity['status'])))invalid();
    return {id:item.id,source_url:item.source_url,title:item.title as string|null,status:item.status as ImportReport['status'],activity_status:item.activity_status as ImportActivity['status']|null,created_at:timestamp(item.created_at),updated_at:timestamp(item.updated_at)};
  });
  return {items,total,offset,limit};
}
export async function readImportHistory(offset=0,signal?:AbortSignal,fetcher:ImportFetcher=fetch):Promise<ImportHistoryPage>{
  if(!Number.isSafeInteger(offset)||offset<0||offset>2000)invalid();
  const response=await fetcher(`/api/imports?offset=${offset}&limit=20`,{headers:{Accept:'application/json'},cache:'no-store',credentials:'same-origin',signal});
  if(!response.ok)throw new ImportRequestError(response.status);
  return parseImportHistory(await response.json());
}
type SelectionStorage=Pick<Storage,'getItem'|'setItem'>;
function key(owner:string):string|null{return /^[A-Za-z0-9_-]{1,100}$/.test(owner)&&!['anonymous','pending'].includes(owner)?`campuspilot.import.selection.v1.${owner}`:null;}
export function readImportSelection(storage:SelectionStorage,owner:string):string|null{
  try{const name=key(owner);if(!name)return null;const value=JSON.parse(storage.getItem(name)??'null');return value?.version===1&&typeof value.id==='string'&&isImportId(value.id)?value.id:null;}catch{return null;}
}
export function saveImportSelection(storage:SelectionStorage,owner:string,id:string):boolean{
  try{const name=key(owner);if(!name||!isImportId(id))return false;storage.setItem(name,JSON.stringify({version:1,id}));return true;}catch{return false;}
}
export function historyStatus(item:ImportHistoryItem):string{
  return item.status==='queued'?'排队中':item.status==='running'||item.activity_status==='pending'?'正在整理':item.status==='interrupted'?'已中断':item.status==='failed'||item.activity_status==='failed'?'整理失败':item.activity_status==='ready'?'报告已生成':'已保存';
}
