import {resolveApiBaseUrl} from './api-core.ts';
export type Fetcher=(input:string|URL,init?:RequestInit)=>Promise<Response>;
export function reply(value:unknown,status=200,headers:HeadersInit={}){return Response.json(value,{status,headers:{'Cache-Control':'no-store',...Object.fromEntries(new Headers(headers))}});}
export function failure(status:number){return reply({error:{code:status===401?'unauthenticated':'request_failed',message:status===401?'请先登录，或重新登录后重试。':'请求暂时无法完成，请稍后重试。'}},status);}
export async function boundedJson(input:Request|Response,limit:number):Promise<unknown>{
  if(Number(input.headers.get('content-length'))>limit||!input.body)throw new Error();
  const reader=input.body.getReader();let size=0;const chunks:Uint8Array[]=[];
  try{while(true){const {done,value}=await reader.read();if(done)break;size+=value.byteLength;if(size>limit)throw new Error();chunks.push(value);}
    const bytes=new Uint8Array(size);let pos=0;for(const chunk of chunks){bytes.set(chunk,pos);pos+=chunk.length;}
    return JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(bytes));
  }finally{await reader.cancel().catch(()=>{});reader.releaseLock();}
}
export function trustedOrigin(request:Request,configured?:string):string|null{
  try{
    const url=new URL(request.url);let expected:string;
    if(configured){const site=new URL(configured);if(!['http:','https:'].includes(site.protocol)||site.origin!==configured||site.username||site.password) return null;expected=site.origin;}
    else{
      resolveApiBaseUrl(url.origin);
      const host=request.headers.get('host');if(!host)return null;
      const browser=new URL('http://'+host);resolveApiBaseUrl(browser.origin);
      if(browser.host!==host||browser.port!==url.port)return null;
      expected=browser.origin;
    }
    if(['cross-site','same-site'].includes(request.headers.get('sec-fetch-site')??''))return null;
    const origin=request.headers.get('origin');
    if(origin!==null)return origin===expected?expected:null;
    // Next may normalize request.url to its internal listener hostname. For a
    // configured public site, compare the real Host to that fixed authority;
    // forwarded-host headers never participate in this decision.
    const sameAuthority=request.headers.get('host')===new URL(expected).host;
    return request.method==='GET'&&sameAuthority?expected:null;
  }catch{return null;}
}
export function privateHeaders(request:Request,origin:string,body?:string):Headers{
  const headers=new Headers({Accept:'application/json',Origin:origin});
  if(body!==undefined)headers.set('Content-Type','application/json');
  const cookies=(request.headers.get('cookie')??'').split(';').map(v=>v.trim()).filter(v=>v.startsWith('campuspilot_session='));
  if(cookies.length===1&&/^campuspilot_session=[A-Za-z0-9_-]{1,256}$/.test(cookies[0]))headers.set('Cookie',cookies[0]);
  return headers;
}
export function upstreamOptions(request:Request,origin:string,body?:string):RequestInit{return {method:request.method,body,headers:privateHeaders(request,origin,body),cache:'no-store',credentials:'omit',redirect:'error',signal:AbortSignal.timeout(15000)};}
export async function errorResponse(response:Response):Promise<Response>{
  const status=[401,403,404,409,413,415,422,429,503].includes(response.status)?response.status:502;
  return failure(status);
}
