import {resolveApiBaseUrl} from './api-core.ts';
import {parseFavoriteIds} from './auth-client.ts';
import {boundedJson,errorResponse,failure,reply,trustedOrigin,upstreamOptions,type Fetcher} from './private-proxy.ts';
export function createFavoritesProxy(configured?:string,fetcher:Fetcher=fetch,siteOrigin?:string){
  return async(request:Request):Promise<Response>=>{
    const origin=trustedOrigin(request,siteOrigin);if(!origin)return failure(403);
    if(!['GET','POST'].includes(request.method))return failure(405);
    let body:string|undefined;
    if(request.method==='POST'){
      if(request.headers.get('content-type')?.split(';')[0].trim().toLowerCase()!=='application/json')return failure(415);
      let value:unknown;try{value=await boundedJson(request,8192);}catch{return failure(413);}
      try{const v=value as {keys?:unknown};const keys=parseFavoriteIds({ids:v?.keys});if(!keys.length||keys.length>20||Object.keys(v).length!==1)throw new Error();body=JSON.stringify({keys});}catch{return failure(422);}
    }
    try{
      const response=await fetcher(new URL('/api/v1/favorites',resolveApiBaseUrl(configured)),upstreamOptions(request,origin,body));
      if(!response.ok)return errorResponse(response);
      return reply({ids:parseFavoriteIds(await boundedJson(response,65536))});
    }catch{return failure(502);}
  };
}
