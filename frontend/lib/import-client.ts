import {isImportId, parseImportReport, importPresentation, type ImportReport} from "./import-report.ts";
export type ImportFetcher = (input:string|URL|Request,init?:RequestInit)=>Promise<Response>;
export class ImportRequestError extends Error {
  readonly status:number;
  constructor(status=0,code='request_failed') {super(status === 401 ? "请先登录，或重新登录后再导入公告。" : status === 403 && code === 'admin_required' ? "此操作需要管理员权限。" : status === 507 ? "本机导入记录已达到存储上限；已有报告仍保留，暂不能创建新导入。" : status === 404 ? "未找到可访问的导入记录，请确认链接及当前账号。" : status === 429 ? "当前导入任务较多，请稍后重试。" : status === 400 || status === 422 ? "网址不受支持或请求有误，请使用允许的公开 HTTPS 来源。" : status === 403 && code === 'untrusted_context' ? "请求来源未通过检查，请从当前网站重新打开页面后重试。" : status === 403 ? "当前账号无法执行此操作。" : "无法读取导入记录，请重试；当前读取范围仍未确认。");this.status=status;}
}
async function request(path:string,init:RequestInit,fetcher:ImportFetcher):Promise<ImportReport> {
  try {
    const response=await fetcher(path,{...init,cache:"no-store",credentials:"same-origin",redirect:"error"});
    if(!response.ok) {
      let code: string|undefined;
      try {const text=await response.text();if(text.length<=8192){const value=JSON.parse(text) as {error?:{code?:unknown}};
        if(typeof value.error?.code==='string'&&['admin_required','untrusted_context'].includes(value.error.code))code=value.error.code;
      }}catch{}
      throw new ImportRequestError(response.status,code);
    }
    return parseImportReport(await response.json());
  } catch(error) {if(error instanceof ImportRequestError) throw error;throw new ImportRequestError();}
}
export async function readImport(id:string,signal?:AbortSignal,fetcher:ImportFetcher=fetch):Promise<ImportReport> {
  if(!isImportId(id)) throw new ImportRequestError(400);
  const report=await request(`/api/imports/${encodeURIComponent(id)}`,{signal,headers:{Accept:"application/json"}},fetcher);
  if(report.id !== id) throw new ImportRequestError();
  return report;
}
export async function startImport(url:string,signal?:AbortSignal,fetcher:ImportFetcher=fetch):Promise<ImportReport> {
  return request("/api/imports",{method:"POST",signal,headers:{Accept:"application/json","Content-Type":"application/json"},body:JSON.stringify({url})},fetcher);
}
function pause(signal?:AbortSignal):Promise<void> {
  return new Promise((resolve,reject)=>{
    signal?.throwIfAborted();
    const cancel=()=>{clearTimeout(timer);reject(new ImportRequestError());};
    const timer=setTimeout(()=>{signal?.removeEventListener("abort",cancel);resolve();},1500);
    signal?.addEventListener("abort",cancel,{once:true});
  });
}
class PollingLimitError extends ImportRequestError {
  constructor() {
    super();
    this.message="检查仍未结束，已暂停自动刷新；请稍后重新读取报告。";
  }
}
type PollOptions = {signal?:AbortSignal;fetcher?:ImportFetcher;wait?:(signal?:AbortSignal)=>Promise<void>;maxReads?:number;maxElapsedMs?:number;now?:()=>number};
export async function pollImport(id:string,onReport:(report:ImportReport)=>void,options:PollOptions={}):Promise<void> {
  const now=options.now??Date.now;
  const started=now();
  const maxReads=options.maxReads??240;
  const maxElapsedMs=options.maxElapsedMs??360000;
  let reads=0;
  while(true) {
    options.signal?.throwIfAborted();
    if(reads>=maxReads || now()-started>=maxElapsedMs) throw new PollingLimitError();
    const report=await readImport(id,options.signal,options.fetcher);
    reads++;
    options.signal?.throwIfAborted();
    onReport(report);
    if(!importPresentation(report).poll) return;
    if(reads>=maxReads || now()-started>=maxElapsedMs) throw new PollingLimitError();
    await (options.wait??pause)(options.signal);
  }
}
