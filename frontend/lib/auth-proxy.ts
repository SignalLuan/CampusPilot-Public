import {resolveApiBaseUrl} from './api-core.ts';
import {parseSession} from './auth-client.ts';
import {boundedJson,errorResponse,failure,reply,trustedOrigin,upstreamOptions,type Fetcher} from './private-proxy.ts';
function authBody(value:unknown,register:boolean):string{
  if(!value||typeof value!=='object'||Array.isArray(value))throw new Error();
  const v=value as Record<string,unknown>,keys=register?['username','password','invite']:['username','password'];
  if(Object.keys(v).some(k=>!keys.includes(k))||['username','password'].some(k=>typeof v[k]!=='string')||('invite' in v&&typeof v.invite!=='string'))throw new Error();
  const username=(v.username as string).trim(),password=[...(v.password as string)];
  if(!username||[...username].length>128||/[\x00-\x1f\x7f]/.test(username)||password.length<(register?6:1)||password.length>128||(register&&'invite' in v&&((v.invite as string).length<1||(v.invite as string).length>128)))throw new Error();
  return JSON.stringify({...v,username});
}
function profileBody(value:unknown):string{
  if(!value||typeof value!=='object'||Array.isArray(value))throw new Error();
  const v=value as Record<string,unknown>;
  if(Object.keys(v).some(k=>!['nickname','avatar'].includes(k))||typeof v.nickname!=='string'||!v.nickname.trim()||[...v.nickname.trim()].length>24||/[\x00-\x1f\x7f]/.test(v.nickname))throw new Error();
  if('avatar' in v&&v.avatar!==null&&(typeof v.avatar!=='string'||v.avatar.length>360000||!/^data:image\/(png|jpeg|webp);base64,[A-Za-z0-9+/=]+$/.test(v.avatar)))throw new Error();
  return JSON.stringify({...v,nickname:v.nickname.trim()});
}
async function avatarResponse(response:Response):Promise<Response>{
  if(response.headers.get('content-type')?.split(';')[0]!=='image/png'||Number(response.headers.get('content-length'))>262144||!response.body)throw new Error();
  const reader=response.body.getReader(),chunks:Uint8Array[]=[];let size=0;
  try{
    while(true){const {done,value}=await reader.read();if(done)break;size+=value.byteLength;if(size>262144)throw new Error();chunks.push(value);}
    const image=new Uint8Array(size);let at=0;for(const chunk of chunks){image.set(chunk,at);at+=chunk.length;}
    if(![137,80,78,71,13,10,26,10].every((byte,i)=>image[i]===byte))throw new Error();
    return new Response(image,{headers:{'Content-Type':'image/png','Cache-Control':'no-store','Vary':'Cookie','X-Content-Type-Options':'nosniff'}});
  }finally{await reader.cancel().catch(()=>{});reader.releaseLock();}
}
export function createAuthProxy(configured?:string,fetcher:Fetcher=fetch,siteOrigin?:string){
  return async(request:Request,action:string):Promise<Response>=>{
    if(!['session','register','profile','avatar'].includes(action))return failure(404);
    const origin=trustedOrigin(request,siteOrigin);if(!origin)return failure(403);
    if(!((action==='register'||action==='profile')?request.method==='POST':action==='avatar'?request.method==='GET':['GET','POST','DELETE'].includes(request.method)))return failure(405);
    let body:string|undefined;
    if(request.method==='POST'){
      if(request.headers.get('content-type')?.split(';')[0].trim().toLowerCase()!=='application/json')return failure(415);
      let value:unknown;try{value=await boundedJson(request,action==='profile'?524288:8192);}catch{return failure(413);}
      try{body=action==='profile'?profileBody(value):authBody(value,action==='register');}catch{return failure(422);}
    }
    try{
      const response=await fetcher(new URL('/api/v1/auth/'+action,resolveApiBaseUrl(configured)),upstreamOptions(request,origin,body));
      if(!response.ok)return errorResponse(response);
      if(action==='avatar')return await avatarResponse(response);
      const session=parseSession(await boundedJson(response,8192));
      const headers=new Headers();
      for(const cookie of response.headers.getSetCookie()){
        // Never let an upstream response set unrelated cookies or widen their domain.
        if(/^campuspilot_session=(?:[A-Za-z0-9_-]*|"");/.test(cookie)&&!/(?:^|;)\s*Domain=/i.test(cookie)&&/(?:^|;)\s*HttpOnly(?:;|$)/i.test(cookie)&&/(?:^|;)\s*SameSite=Strict(?:;|$)/i.test(cookie)&&/(?:^|;)\s*Path=\/(?:;|$)/i.test(cookie))headers.append('Set-Cookie',cookie);
      }
      return reply(session,response.status,headers);
    }catch{return failure(502);}
  };
}
