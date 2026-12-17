import {safeSourceUrl} from './domain.ts';
export type SourceKind='wechat'|'website'|'mixed';
export type SharedSource={id:string;name:string;url:string;kind:SourceKind;status:'available'|'limited';note:string};
export type SourceVerification={state:'queued'|'checking'|'verified'|'needs_link'|'needs_review'|'limited'|'failed';checked_at:string|null;message:string;evidence:{url:string;title:string}[];attempts:number};
export type SourceMonitoring={window_start_at?:string|null;last_successful_at?:string|null;backfill_state?:'waiting'|'retrying'|'limited'|'checked';mode:'public_links';last_checked_at:string|null;next_check_at:string|null;discovery_state:'waiting'|'checked'|'limited';message:string;article_count:number};
export type SourceRequest={id:string;name:string;url:string;note:string;status:'pending'|'awaiting_confirmation'|'connected'|'limited'|'unavailable';source_id:string|null;candidate:SharedSource|null;message:string;created_at:string;username?:string;verification?:SourceVerification;registration_ready?:boolean;collection_state?:'not_started'|'shared'|'queued'|'collected'|'failed';monitoring?:SourceMonitoring};
function invalid():never{throw new Error('关注来源响应无效');}
function object(v:unknown):Record<string,unknown>{return v&&typeof v==='object'&&!Array.isArray(v)?v as Record<string,unknown>:invalid();}
function text(v:unknown,max:number,required=false):string{if(typeof v!=='string'||[...v].length>max||/\x00/.test(v)||(required&&!v.trim()))invalid();return v;}
export function sourceId(v:unknown):string{const id=text(v,100,true);return /^[A-Za-z0-9._-]+$/.test(id)?id:invalid();}
function array(v:unknown,max:number):unknown[]{return Array.isArray(v)&&v.length<=max?v:invalid();}
function link(v:unknown,optional=false):string{const url=text(v,2048,!optional);if(optional&&!url)return '';return safeSourceUrl(url)?url:invalid();}
function isWechatArticleUrl(value:string):boolean{
  if(!safeSourceUrl(value))return false;
  const url=new URL(value);
  if(url.protocol!=='https:'||url.hostname!=='mp.weixin.qq.com'||url.port)return false;
  if(/^\/s\/[A-Za-z0-9_-]+$/.test(url.pathname))return true;
  return url.pathname==='/s'&&url.searchParams.getAll('__biz').length===1&&!!url.searchParams.get('__biz')?.trim()&&url.searchParams.getAll('mid').length===1&&/^\d+$/.test(url.searchParams.get('mid')??'');
}
function source(v:unknown):SharedSource{
  const s=object(v);if(!['wechat','website','mixed'].includes(s.kind as string)||!['available','limited'].includes(s.status as string))invalid();
  return {id:sourceId(s.id),name:text(s.name,120,true),url:link(s.url),kind:s.kind as SourceKind,status:s.status as SharedSource['status'],note:text(s.note,2000)};
}
export function parseSourceDirectory(v:unknown):{sources:SharedSource[];scope:'shared_public'}{
  const value=object(v);if(value.scope!=='shared_public')invalid();const sources=array(value.sources,2000).map(source);
  if(new Set(sources.map(s=>s.id)).size!==sources.length)invalid();return {sources,scope:'shared_public'};
}
export function parseFollows(v:unknown):{source_ids:string[];version:string}{const value=object(v);return {source_ids:[...new Set(array(value.source_ids,2000).map(sourceId))],version:text(value.version,200,true)};}
function verification(v:unknown):SourceVerification{
  const value=object(v);if(!['queued','checking','verified','needs_link','needs_review','limited','failed'].includes(value.state as string)||!Number.isSafeInteger(value.attempts)||(value.attempts as number)<0)invalid();
  return {state:value.state as SourceVerification['state'],checked_at:value.checked_at===null?null:text(value.checked_at,100,true),message:text(value.message,2000),evidence:array(value.evidence,50).map(v=>{const e=object(v);return {url:link(e.url),title:text(e.title,500)};}),attempts:value.attempts as number};
}
function monitoring(v:unknown):SourceMonitoring{
  const value=object(v);if(value.mode!=='public_links'||!['waiting','checked','limited'].includes(value.discovery_state as string)||!Number.isSafeInteger(value.article_count)||(value.article_count as number)<0)invalid();
  const timestamp=(v:unknown)=>{if(v===null)return null;const result=text(v,100,true);if(!Number.isFinite(Date.parse(result)))invalid();return result;};
  if(value.backfill_state!==undefined&&!['waiting','retrying','limited','checked'].includes(value.backfill_state as string))invalid();
  return {...(value.window_start_at!==undefined?{window_start_at:timestamp(value.window_start_at)}:{}),...(value.last_successful_at!==undefined?{last_successful_at:timestamp(value.last_successful_at)}:{}),...(value.backfill_state!==undefined?{backfill_state:value.backfill_state as SourceMonitoring['backfill_state']}:{}),mode:'public_links',last_checked_at:timestamp(value.last_checked_at),next_check_at:timestamp(value.next_check_at),discovery_state:value.discovery_state as SourceMonitoring['discovery_state'],message:text(value.message,1000),article_count:value.article_count as number};
}
export function parseSourceRequests(v:unknown,admin=false):SourceRequest[]{
  return array(object(v).requests,2000).map(v=>{
    const s=object(v);if(!['pending','awaiting_confirmation','connected','limited','unavailable'].includes(s.status as string))invalid();
    const candidate=s.candidate===null?null:source(s.candidate),source_id=s.source_id===null?null:sourceId(s.source_id);
    if(candidate&&candidate.id!==source_id)invalid();
    if(s.status==='awaiting_confirmation'&&(!candidate||!source_id))invalid();
    if(s.collection_state!==undefined&&!['not_started','shared','queued','collected','failed'].includes(s.collection_state as string))invalid();
    if(s.registration_ready!==undefined&&typeof s.registration_ready!=='boolean')invalid();
    return {...(s.monitoring===undefined?{}:{monitoring:monitoring(s.monitoring)}),...(s.registration_ready===undefined?{}:{registration_ready:s.registration_ready as boolean}),...(s.verification===undefined?{}:{verification:verification(s.verification)}),...(s.collection_state===undefined?{}:{collection_state:s.collection_state as SourceRequest['collection_state']}),id:sourceId(s.id),name:text(s.name,120,true),url:link(s.url,true),note:text(s.note,500),status:s.status as SourceRequest['status'],source_id,candidate,message:text(s.message,2000),created_at:text(s.created_at,100,true),...(admin&&s.username!==undefined?{username:text(s.username,128,true)}:{})};
  });
}
export function validateFollowingBody(action:string,v:unknown):string{
  const value=object(v);let keys:string[];
  if(action==='directory'){keys=['source_id'];sourceId(value.source_id);}
  else if(action==='follows'){keys=['source_ids'];array(value.source_ids,2000).map(sourceId);}
  else if(action==='requests'){keys=['name','url','note'];const name=text(value.name,120);const url=link(value.url);if(name!==''||!isWechatArticleUrl(url))invalid();text(value.note,500);}
  else if(action==='recheck'||action==='approve'||action==='connect'){keys=['request_id'];sourceId(value.request_id);}
  else if(action==='confirm'){keys=['request_id','source_id'];sourceId(value.request_id);sourceId(value.source_id);}
  else if(action==='review'){
    keys=['request_id','status','source_id','message'];sourceId(value.request_id);text(value.message,500);
    if(!['awaiting_confirmation','limited','unavailable'].includes(value.status as string))invalid();
    if(value.source_id!==null)sourceId(value.source_id);if(value.status==='awaiting_confirmation'&&value.source_id===null)invalid();
  }else invalid();
  if(Object.keys(value).length!==keys.length||keys.some(k=>!Object.hasOwn(value,k)))invalid();return JSON.stringify(value);
}

export function buildReviewDecision(request_id:string,status:'awaiting_confirmation'|'limited'|'unavailable',candidateId:string,message:string){
  return {request_id,status,source_id:status==='awaiting_confirmation'?(candidateId||null):null,message};
}

export function followingFailureMessage(status:number):string{
  return status===409?'候选来源已更新，请重新读取后确认':status===403?'当前账号没有处理来源申请的权限。':status===429?'操作过于频繁，请稍后重试。':status===422?'请检查填写内容；来源可能已更新，请重新读取后重试。':'关注来源暂时无法读取或保存，请稍后重试。';
}

export function filterSources(sources:readonly SharedSource[],query:string):SharedSource[]{
  const search=query.trim().toLocaleLowerCase();if(!search)return [...sources];
  return sources.filter(source=>[source.name,source.id,source.url,source.kind,source.kind==='wechat'?'公众号':source.kind==='website'?'网站':'公众号 网站 mixed'].join(' ').toLocaleLowerCase().includes(search));
}

export function sourceRequestFromInput(input:string,note:string):{name:string;url:string;note:string}{
  const value=input.trim();if(!value)throw new Error('请粘贴一篇公众号文章链接。');
  if(!isWechatArticleUrl(value))throw new Error('请粘贴有效的 HTTPS 微信公众号文章链接（mp.weixin.qq.com），不能只填公众号名称。');
  const result={name:'',url:new URL(value).href,note:note.trim()};
  try{validateFollowingBody('requests',result);}catch{throw new Error('请检查公众号文章链接；补充说明最多500字。');}
  return result;
}
