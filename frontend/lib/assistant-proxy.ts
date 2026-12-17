import {resolveApiBaseUrl} from './api-core.ts';
import {boundedJson,failure,reply,trustedOrigin,upstreamOptions,type Fetcher} from './private-proxy.ts';
import {imageInputs,MAX_IMAGE_BYTES,IMAGE_TYPES} from './assistant-images.ts';
import {validNoticeKey} from './assistant-selection.ts';
import {parseConversation,parseConversations,parseNotices,parseTurn,parseSourceStatuses,parseFacts} from './assistant-client.ts';

function validateBody(value:unknown,action:string):unknown{
  if(!value||typeof value!=='object'||Array.isArray(value))throw new Error();
  const v=value as Record<string,unknown>,keys=Object.keys(v);
  if(action==='messages'||action==='stream'){
    if(keys.some(k=>!['text','request_id','expected_revision','intent','images','thinking'].includes(k))||typeof v.text!=='string'||!v.text.trim()||[...v.text].length>2000||typeof v.request_id!=='string'||!/^[a-f0-9]{32}$/.test(v.request_id)||!Number.isSafeInteger(v.expected_revision)||Number(v.expected_revision)<1||v.intent!==undefined&&!['chat','plan'].includes(String(v.intent)))throw new Error();
    const images=v.images===undefined?undefined:imageInputs(v.images);
    if(v.thinking!==undefined&&typeof v.thinking!=='boolean'||v.intent==='plan'&&images?.length)throw new Error();
    return {...(images!==undefined?{images}:{}),...(v.thinking!==undefined?{thinking:v.thinking}:{}),text:v.text,request_id:v.request_id,expected_revision:v.expected_revision,...(v.intent!==undefined?{intent:v.intent}:{})};
  }
  if(action==='cancel'){if(keys.length)throw new Error();return {};}
  if(action==='create'&&(keys.length!==1||!keys.includes('notice_ids')))throw new Error();
  if(action==='update'&&(!keys.length||keys.some(k=>!['notice_ids','title','use_profile','facts','pinned'].includes(k))))throw new Error();
  if('facts' in v)parseFacts(v.facts);
  if('notice_ids' in v&&(!Array.isArray(v.notice_ids)||v.notice_ids.length>5||!v.notice_ids.every(validNoticeKey)||new Set(v.notice_ids).size!==v.notice_ids.length))throw new Error();
  if('title' in v&&(typeof v.title!=='string'||!v.title.trim()||[...v.title].length>80))throw new Error();
  if('use_profile' in v&&typeof v.use_profile!=='boolean')throw new Error();
  if('pinned' in v&&typeof v.pinned!=='boolean')throw new Error();
  return v;
}
export function createAssistantProxy(configured?:string,fetcher:Fetcher=fetch,siteOrigin?:string){
  return async(request:Request,path:string[]):Promise<Response>=>{
    const origin=trustedOrigin(request,siteOrigin);if(!origin)return failure(403);
    const method=request.method,id=path[1];let action:string;
    if(path.length===1&&['notices','notice-status'].includes(path[0])&&method==='GET')action=path[0];
    else if(path.length===1&&path[0]==='conversations'&&['GET','POST'].includes(method))action=method==='GET'?'list':'create';
    else if(path[0]==='conversations'&&/^[a-f0-9]{32}$/.test(id??'')&&path.length===2&&['GET','PATCH','DELETE'].includes(method))action=method==='GET'?'get':method==='PATCH'?'update':'delete';
    else if(path[0]==='conversations'&&/^[a-f0-9]{32}$/.test(id??'')&&path.length===3&&['messages','cancel','stream'].includes(path[2])&&method==='POST')action=path[2];
    else if(path[0]==='conversations'&&/^[a-f0-9]{32}$/.test(id??'')&&path.length===4&&path[2]==='images'&&/^[a-f0-9]{32}$/.test(path[3])&&method==='GET')action='image';
    else return failure(404);
    if(action==='image'&&!new Headers(upstreamOptions(request,origin).headers).has('cookie'))return failure(401);
    let body:string|undefined;
    if(['POST','PATCH'].includes(method)){
      if(request.headers.get('content-type')?.split(';')[0].trim().toLowerCase()!=='application/json')return failure(415);
      let value:unknown;try{value=await boundedJson(request,['messages','stream'].includes(action)?18*1024*1024:16384);}catch{return failure(413);}
      try{body=JSON.stringify(validateBody(value,action));}catch{return failure(422);}
    }
    try{
      const url=new URL('/api/v1/assistant/'+path.join('/'),resolveApiBaseUrl(configured));
      if(action==='notices'||action==='notice-status'){
        const incoming=new URL(request.url);const q=incoming.searchParams.get('q')??'';
        if([...q].length>100)return failure(422);url.searchParams.set('q',q);
        const selected=incoming.searchParams.getAll('notice');
        if(selected.length>5||!selected.every(validNoticeKey))return failure(422);
        for(const key of selected)url.searchParams.append('notice',key);
      }
      if(action==='get'){
        const before=new URL(request.url).searchParams.get('before');
        if(before!==null){if(!/^[1-9][0-9]{0,14}$/.test(before))return failure(422);url.searchParams.set('before',before);}
      }
      const response=await fetcher(url,{...upstreamOptions(request,origin,body),signal:AbortSignal.any([request.signal,AbortSignal.timeout(action==='stream'?390000:45000)])});
      if(!response.ok){
        const status=[401,403,404,409,413,415,422,429,503].includes(response.status)?response.status:502;
        let code='assistant_unavailable';try{const v=await boundedJson(response,8192) as {error?:{code?:unknown}};if(typeof v.error?.code==='string'&&/^[a-z_]{1,100}$/.test(v.error.code))code=v.error.code;}catch{/* Never forward upstream bodies. */}
        return reply({error:{code}},status);
      }
      if(action==='image'){
        const mime=response.headers.get('content-type')?.split(';')[0].trim().toLowerCase();
        if(!IMAGE_TYPES.includes(mime as typeof IMAGE_TYPES[number])||Number(response.headers.get('content-length'))>MAX_IMAGE_BYTES||!response.body)throw new Error();
        const reader=response.body.getReader(),chunks:Uint8Array[]=[];let size=0;
        try{while(true){const part=await reader.read();if(part.done)break;size+=part.value.byteLength;if(size>MAX_IMAGE_BYTES)throw new Error();chunks.push(part.value);}}
        finally{await reader.cancel().catch(()=>{});reader.releaseLock();}
        if(!size)throw new Error();
        const bytes=new Uint8Array(size);let offset=0;for(const chunk of chunks){bytes.set(chunk,offset);offset+=chunk.byteLength;}
        return new Response(bytes,{headers:{'Content-Type':mime!,'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Content-Disposition':'inline'}});
      }
      if(action==='stream'){
        if(!response.headers.get('content-type')?.startsWith('text/event-stream')||!response.body)throw new Error();
        const reader=response.body.getReader();let size=0;
        const stream=new ReadableStream<Uint8Array>({async pull(controller){try{const part=await reader.read();if(part.done){controller.close();return;}size+=part.value.byteLength;if(size>2*1024*1024){await reader.cancel();controller.error(new Error('stream_limit'));return;}controller.enqueue(part.value);}catch{controller.error(new Error('stream_interrupted'));}},async cancel(){await reader.cancel();}});
        return new Response(stream,{headers:{'Content-Type':'text/event-stream; charset=utf-8','Cache-Control':'no-store','X-Accel-Buffering':'no'}});
      }
      const value=await boundedJson(response,4*1024*1024);
      if(action==='delete'){if(!(value as {deleted?:unknown})?.deleted)throw new Error();return reply({deleted:true});}
      const parsed=action==='notices'?parseNotices(value):action==='notice-status'?parseSourceStatuses(value):action==='list'?parseConversations(value):action==='messages'?parseTurn(value):parseConversation(value);
      return reply(parsed,response.status);
    }catch{return failure(502);}
  };
}
