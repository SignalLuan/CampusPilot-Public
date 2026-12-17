import type {ImportFetcher} from "./import-client.ts";
import {resolveApiBaseUrl} from "./api-core.ts";
import {safeSourceUrl} from "./domain.ts";
import {isImportId,parseImportReport} from "./import-report.ts";
import {privateHeaders,trustedOrigin,upstreamOptions} from './private-proxy.ts';
import {parseSession} from './auth-client.ts';
import {parseImportHistory} from './import-history.ts';
function reply(value:unknown,status:number) {return Response.json(value,{status,headers:{"Cache-Control":"no-store",Vary:'Cookie'}});}
function failure(status:number,code='request_failed') {return reply({error:{code}},status);}
async function upstreamFailure(response:Response):Promise<Response>{
  let code='request_failed';
  try {const value=await boundedJson(response,8192) as {error?:{code?:unknown}};
    const allowed=response.status===401?['authentication_required','unauthenticated']:response.status===403?['admin_required','untrusted_context']:[];
    if(typeof value.error?.code==='string'&&allowed.includes(value.error.code))code=value.error.code;
  } catch {/* Never forward raw upstream messages. */}
  return failure([400,401,403,404,413,415,422,429,503,507].includes(response.status)?response.status:502,code);
}
async function boundedJson(request:Request|Response,limit:number):Promise<unknown> {
  const declared=request.headers.get("content-length");
  if(declared !== null && (!/^\d+$/.test(declared) || Number(declared)>limit)) throw new Error();
  if(!request.body) throw new Error();
  const reader=request.body.getReader();let length=0;const chunks:Uint8Array[]=[];
  try {
    while(true) {const {done,value}=await reader.read();if(done)break;length+=value.byteLength;if(length>limit)throw new Error();chunks.push(value);}
    const joined=new Uint8Array(length);let offset=0;for(const chunk of chunks){joined.set(chunk,offset);offset+=chunk.byteLength;}
    return JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(joined));
  } finally {await reader.cancel().catch(()=>{});reader.releaseLock();}
}
export function createImportProxy(configured?:string,fetcher:ImportFetcher=fetch,siteOrigin?:string) {
  async function contextHeaders(request:Request,origin:string,body?:string):Promise<Headers|Response>{
    try{
      const sessionResponse=await fetcher(new URL('/api/v1/auth/session',resolveApiBaseUrl(configured)),{
        method:'GET',headers:privateHeaders(request,origin),credentials:'omit',cache:'no-store',redirect:'error',signal:AbortSignal.timeout(10000),
      });
      if(!sessionResponse.ok)return upstreamFailure(sessionResponse);
      const session=parseSession(await boundedJson(sessionResponse,8192));
      if(session.mode==='local'){
        try{resolveApiBaseUrl(origin);}catch{return failure(403,'untrusted_context');}
        return new Headers({Accept:'application/json',...(body===undefined?{}:{'Content-Type':'application/json'})});
      }
      return privateHeaders(request,origin,body);
    }catch{return failure(502);}
  }
  async function upstream(path:string,init:RequestInit,expectedId?:string):Promise<Response> {
    try {
      const base=resolveApiBaseUrl(configured);
      const response=await fetcher(new URL(path,base),{...init,headers:init.headers??{Accept:"application/json"},credentials:"omit",cache:"no-store",redirect:"error",signal:AbortSignal.timeout(10000)});
      if(!response.ok) return upstreamFailure(response);
      const report=parseImportReport(await boundedJson(response,8*1024*1024));
      if(expectedId && report.id !== expectedId) return failure(502);
      return reply(report,init.method === "POST" ? 202 : 200);
    } catch {return failure(502);}
  }
  return {
    async list(request:Request):Promise<Response>{
      const origin=trustedOrigin(request,siteOrigin);if(!origin)return failure(403,'untrusted_context');
      const params=new URL(request.url).searchParams;
      if([...params.keys()].some(key=>!['offset','limit'].includes(key))||params.getAll('offset').length>1||params.getAll('limit').length>1)return failure(400);
      const offset=params.get('offset')??'0',limit=params.get('limit')??'20';
      if(!/^\d{1,4}$/.test(offset)||Number(offset)>2000||!/^\d{1,2}$/.test(limit)||Number(limit)<1||Number(limit)>50)return failure(400);
      const headers=await contextHeaders(request,origin);if(headers instanceof Response)return headers;
      try{
        const response=await fetcher(new URL(`/api/v1/imports?offset=${Number(offset)}&limit=${Number(limit)}`,resolveApiBaseUrl(configured)),{method:'GET',headers,credentials:'omit',cache:'no-store',redirect:'error',signal:AbortSignal.timeout(10000)});
        if(!response.ok)return upstreamFailure(response);
        const result=parseImportHistory(await boundedJson(response,512*1024));
        if(result.offset!==Number(offset)||result.limit!==Number(limit))return failure(502);
        return reply(result,200);
      }catch{return failure(502);}
    },
    async post(request:Request):Promise<Response> {
      const origin=trustedOrigin(request,siteOrigin);
      if(!origin) return failure(403,'untrusted_context');
      if(request.headers.get("content-type")?.split(";")[0].trim().toLowerCase() !== "application/json") return failure(415);
      let value:unknown;
      try {value=await boundedJson(request,8192);} catch {return failure(400);}
      if(!value || typeof value !== "object" || Array.isArray(value))return failure(400);
      const body=value as Record<string,unknown>;
      if(Object.keys(body).length !== 1 || typeof body.url !== "string" || body.url.length>4096 || !safeSourceUrl(body.url) || !body.url.startsWith("https://"))return failure(400);
      const encoded=JSON.stringify({url:body.url});
      const headers=await contextHeaders(request,origin,encoded);if(headers instanceof Response)return headers;
      return upstream("/api/v1/imports",{method:"POST",body:encoded,headers});
    },
    async get(id:string,request?:Request):Promise<Response> {
      if(!isImportId(id))return failure(400);
      const origin=request?trustedOrigin(request,siteOrigin):null;
      if(request&&!origin)return failure(403,'untrusted_context');
      return upstream(`/api/v1/imports/${encodeURIComponent(id)}`,request&&origin?upstreamOptions(request,origin):{headers:{Accept:'application/json'}},id);
    },
  };
}
