import {resolveApiBaseUrl} from './api-core.ts';
import {parseProfile,parseSnapshot} from './profile-client.ts';
import {boundedJson,errorResponse,failure,reply,trustedOrigin,upstreamOptions,type Fetcher} from './private-proxy.ts';
export function createProfileProxy(configured?:string,fetcher:Fetcher=fetch,siteOrigin?:string){
  return async(request:Request):Promise<Response>=>{
    const origin=trustedOrigin(request,siteOrigin);if(!origin)return failure(403);
    if(!['GET','PUT','DELETE'].includes(request.method))return failure(405);
    let body:string|undefined;
    if(request.method==='PUT'){
      if(request.headers.get('content-type')?.split(';')[0].trim().toLowerCase()!=='application/json')return failure(415);
      let value:unknown;try{value=await boundedJson(request,128*1024);}catch{return failure(413);}
      try{body=JSON.stringify(parseProfile(value));}catch{return failure(422);}
    }
    try{
      const response=await fetcher(new URL('/api/v1/personal',resolveApiBaseUrl(configured)),upstreamOptions(request,origin,body));
      if(!response.ok)return errorResponse(response);
      return reply(parseSnapshot(await boundedJson(response,4*1024*1024)));
    }catch{return failure(502);}
  };
}
