import {resolveApiBaseUrl} from './api-core.ts';
import {parseFollows,parseSourceDirectory,parseSourceRequests,validateFollowingBody} from './following-client.ts';
import {boundedJson,errorResponse,failure,reply,trustedOrigin,upstreamOptions,type Fetcher} from './private-proxy.ts';
const endpoints={directory:{path:'/api/v1/me/sources',methods:['GET','DELETE']},connect:{path:'/api/v1/me/source-requests/connect',methods:['POST']},approve:{path:'/api/v1/admin/source-requests/approve',methods:['POST']},recheck:{path:'/api/v1/me/source-requests/recheck',methods:['POST']},sources:{path:'/api/v1/sources',methods:['GET']},follows:{path:'/api/v1/me/follows',methods:['GET','PUT']},requests:{path:'/api/v1/me/source-requests',methods:['GET','POST']},review:{path:'/api/v1/admin/source-requests',methods:['GET','PUT']},confirm:{path:'/api/v1/me/source-requests/confirm',methods:['POST']}} as const;
export function createFollowingProxy(configured?:string,fetcher:Fetcher=fetch,siteOrigin?:string){
  return async(request:Request,action:string):Promise<Response>=>{
    if(!Object.hasOwn(endpoints,action))return failure(404);
    const endpoint=endpoints[action as keyof typeof endpoints],origin=trustedOrigin(request,siteOrigin);if(!origin)return failure(403);
    if(!(endpoint.methods as readonly string[]).includes(request.method))return failure(405);
    let body:string|undefined;
    if(request.method!=='GET'){
      if(request.headers.get('content-type')?.split(';')[0].trim().toLowerCase()!=='application/json')return failure(415);
      let value:unknown;try{value=await boundedJson(request,8192);}catch{return failure(413);}
      try{body=validateFollowingBody(action,value);}catch{return failure(422);}
    }
    try{
      const response=await fetcher(new URL(endpoint.path,resolveApiBaseUrl(configured)),upstreamOptions(request,origin,body));if(!response.ok)return errorResponse(response);
      const value=await boundedJson(response,2*1024*1024);
      const result=(action==='sources'||action==='directory')?parseSourceDirectory(value):action==='follows'?parseFollows(value):{requests:parseSourceRequests(value,action==='review'||action==='approve')};
      return reply(result,response.status);
    }catch{return failure(502);}
  };
}
