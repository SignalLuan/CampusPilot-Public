import {validNoticeKey} from './assistant-selection.ts';
import {MAX_IMAGE_BYTES,IMAGE_TYPES} from './assistant-images.ts';

export type NoticeMeta={key:string;title:string;href:string;url?:string;fingerprint?:string};
export type Citation={notice_id:string;title:string;href:string;fingerprint:string;excerpt:string;source_id:string;resource_kind:string};
export type SourceStatus={key:string;state:'available'|'unavailable'|'temporary';fingerprint:string|null};
export type Paragraph={kind:'message'|'fact'|'advice'|'unknown';text:string;citations:Citation[]};
export type Facts={graduation_year?:number;cet4_score?:number;rank_percent?:number;education?:string;school?:string;college?:string};
export type AssistantImage={id:string;name:string;content_type:string;width:number;height:number;byte_size:number;href:string};
export type Turn={images:AssistantImage[];thinking:boolean;id:string;text:string;status:'queued'|'running'|'finished'|'failed'|'interrupted';reason:string|null;answer:{paragraphs:Paragraph[];pending_action_id?:string;tool_trace?:{step:number;tool:string}[]}|null;profile_dependent:boolean;sources:NoticeMeta[];created_at:string;seq?:number;intent?:'chat'|'plan'};
export type Conversation={id:string;title:string;notice_ids:string[];use_profile:boolean;pinned?:boolean;facts?:Facts;revision:number;updated_at:string;turns?:Turn[];wait_reason?:string|null;has_more?:boolean;next_before?:number|null};
function object(value:unknown):Record<string,unknown>{if(!value||typeof value!=='object'||Array.isArray(value))throw new Error('invalid_response');return value as Record<string,unknown>;}
function text(value:unknown,max=2000):string{if(typeof value!=='string'||[...value].length>max)throw new Error('invalid_response');return value;}
function id(value:unknown):string{if(typeof value!=='string'||!/^[a-f0-9]{32}$/.test(value))throw new Error('invalid_response');return value;}
function array(value:unknown,max:number):unknown[]{if(!Array.isArray(value)||value.length>max)throw new Error('invalid_response');return value;}
function key(value:unknown):string{if(!validNoticeKey(value))throw new Error('invalid_response');return value;}
function href(value:unknown,notice:string):string{
  const [kind,ref]=notice.split(':');const expected=(kind==='reference'?'/opportunities/':kind==='imported'?'/import?id=':'/updates/')+ref;
  if(value!==expected)throw new Error('invalid_response');return expected;
}
function bool(value:unknown):boolean{if(typeof value!=='boolean')throw new Error('invalid_response');return value;}
export function parseFacts(value:unknown):Facts{
  const v=object(value),result:Facts={};
  for(const [key,item] of Object.entries(v)){
    if(['graduation_year','cet4_score','rank_percent'].includes(key)){
      const [min,max]=key==='graduation_year'?[2000,2100]:key==='cet4_score'?[0,710]:[0,100];
      if(typeof item!=='number'||!Number.isSafeInteger(item)||item<min||item>max)throw new Error('invalid_facts');
      (result as Record<string,unknown>)[key]=item;
    }else if(['education','school','college'].includes(key))(result as Record<string,unknown>)[key]=text(item,100);
    else throw new Error('invalid_facts');
  }return result;
}
export function parseNotice(value:unknown):NoticeMeta{
  const v=object(value),notice=key(v.key);
  return {key:notice,title:text(v.title,300),href:href(v.href,notice),...(typeof v.url==='string'?{url:text(v.url,4000)}:{}),...(typeof v.fingerprint==='string'?{fingerprint:text(v.fingerprint,64)}:{})};
}
function parseImage(value:unknown,conversation?:string):AssistantImage{
  const v=object(value),image=id(v.id);
  if(Object.keys(v).some(key=>!['id','name','content_type','width','height','byte_size','href'].includes(key)))throw new Error('invalid_response');
  if(!IMAGE_TYPES.includes(v.content_type as typeof IMAGE_TYPES[number])||![v.width,v.height,v.byte_size].every(n=>Number.isSafeInteger(n)&&Number(n)>0)||Number(v.byte_size)>MAX_IMAGE_BYTES||Number(v.width)*Number(v.height)>24000000)throw new Error('invalid_response');
  if(typeof v.href!=='string'||!new RegExp('^/api/assistant/conversations/'+(conversation??'[a-f0-9]{32}')+'/images/'+image+'$').test(v.href))throw new Error('invalid_response');
  return {id:image,name:text(v.name,200),content_type:String(v.content_type),width:Number(v.width),height:Number(v.height),byte_size:Number(v.byte_size),href:v.href};
}
export function parseTurn(value:unknown,conversation?:string):Turn{
  const v=object(value),status=v.status;
  if(!['queued','running','finished','failed','interrupted'].includes(String(status)))throw new Error('invalid_response');
  let answer:Turn['answer']=null;
  if(v.answer!==null){const a=object(v.answer);answer={paragraphs:array(a.paragraphs,8).map(raw=>{
    const p=object(raw);if(!['message','fact','advice','unknown'].includes(String(p.kind)))throw new Error('invalid_response');
    const citations=array(p.citations,5).map(raw=>{const c=object(raw),notice=key(c.notice_id);return {notice_id:notice,title:text(c.title,300),href:href(c.href,notice),fingerprint:text(c.fingerprint,64),excerpt:text(c.excerpt,400),source_id:text(c.source_id??'body',100),resource_kind:text(c.resource_kind??'body',50)};});
    if(p.kind==='fact'&&!citations.length)throw new Error('invalid_response');
    return {kind:p.kind as Paragraph['kind'],text:text(p.text,p.kind==='message'?16000:2000),citations};
  }),...(a.pending_action_id!==undefined?{pending_action_id:id(a.pending_action_id)}:{}),...(a.tool_trace!==undefined?{tool_trace:array(a.tool_trace,9).map(raw=>{const t=object(raw);if(!Number.isInteger(t.step)||Number(t.step)<1||Number(t.step)>3||!['read_selected_notices','check_conditions','propose_plan'].includes(String(t.tool)))throw new Error('invalid_response');return {step:Number(t.step),tool:String(t.tool)};})}:{})};}
  if(v.seq!==undefined&&(!Number.isSafeInteger(v.seq)||Number(v.seq)<1))throw new Error('invalid_response');
  return {images:array(v.images===undefined?[]:v.images,3).map(raw=>parseImage(raw,conversation)),thinking:v.thinking===undefined?false:bool(v.thinking),id:id(v.id),text:text(v.text),status:status as Turn['status'],reason:v.reason===null?null:text(v.reason,100),answer,profile_dependent:bool(v.profile_dependent),sources:array(v.sources,5).map(parseNotice),created_at:text(v.created_at,100),...(v.seq!==undefined?{seq:Number(v.seq)}:{})};
}
export function parseConversation(value:unknown):Conversation{
  const v=object(value);if(!Number.isInteger(v.revision)||Number(v.revision)<1)throw new Error('invalid_response');
  return {id:id(v.id),title:text(v.title,80),notice_ids:array(v.notice_ids,5).map(key),use_profile:bool(v.use_profile),pinned:v.pinned===undefined?false:bool(v.pinned),facts:parseFacts(v.facts??{}),revision:Number(v.revision),updated_at:text(v.updated_at,100),
    ...(v.turns!==undefined?{turns:array(v.turns,100).map(raw=>parseTurn(raw,id(v.id)))}:{}),...(v.wait_reason!==undefined?{wait_reason:v.wait_reason===null?null:text(v.wait_reason,100)}:{}),
    ...(v.has_more!==undefined?{has_more:bool(v.has_more),next_before:v.next_before===null?null:Number.isSafeInteger(v.next_before)&&Number(v.next_before)>0?Number(v.next_before):(()=>{throw new Error('invalid_response');})()}: {})};
}
export function parseSourceStatuses(value:unknown){return {items:array(object(value).items,5).map(raw=>{const v=object(raw);if(!['available','unavailable','temporary'].includes(String(v.state)))throw new Error('invalid_response');return {key:key(v.key),state:v.state as SourceStatus['state'],fingerprint:v.fingerprint===null?null:text(v.fingerprint,64)};})};}
export function parseConversations(value:unknown){return {items:array(object(value).items,100).map(parseConversation)};}
export function parseNotices(value:unknown){const v=object(value);if(!Number.isInteger(v.total)||Number(v.total)<0)throw new Error('invalid_response');return {items:array(v.items,100).map(parseNotice),total:Number(v.total)};}
export function assistantMessage(code:string):string{
  const messages:Record<string,string>={invalid_images:'图片无法读取，请选择有效的 JPEG、PNG 或 WebP 图片。',invalid_image_name:'图片名称无效，请重命名后发送。',invalid_image_data:'图片损坏或无法读取，请重新选择。',invalid_image_type:'仅支持 JPEG、PNG、WebP 图片。',image_too_large:'每张图片不能超过4 MiB，请压缩后重试。',normalized_image_too_large:'图片处理后超过4 MiB，请压缩后重试。',image_dimensions_too_large:'图片像素过多，请缩小到2400万像素以内。',animated_image_not_supported:'暂不支持动图，请选择静态图片。',account_image_storage_limit:'本账号的图片存储空间已满，请删除不再需要的对话后重试。',global_image_storage_limit:'服务端图片存储空间已满，请稍后重试。',image_storage_limit:'图片存储空间已满，请删除不再需要的对话后重试。',images_not_supported_for_plan:'请先在普通聊天中分析图片，再添加通知生成计划。',authentication_required:'请先登录后开始聊天。',account_mode_required:'智能助理需要账号模式，请先登录。',
    select_one_to_five_notices:'请先选择1—5条通知。',notice_unavailable:'所选通知暂时不可读取，请移除后重新选择。',notice_text_unavailable:'这条通知暂时没有可分析的已保存正文。',
    notice_too_long_choose_shorter:'这条通知超过首版分析长度，请先选择较短通知。',materials_too_long_select_fewer:'材料总量过长，请减少所选通知。',
    question_already_pending:'你已有一个问题在排队或处理中，请等待或先取消。',request_content_changed:'这次请求的内容已改变，请新建一次提问。',
    model_unavailable:'服务端尚未配置可用模型；问题已保留，暂不生成回答。',budget:'今日模型共享额度已用完，问题保留排队；你也可以取消。',queue:'问题已排队，等待共享模型空闲。',
    answer_failed_no_automatic_retry:'这次回复没有生成成功，请重新提问。',notice_version_changed:'通知内容已经更新，请核对最新版本后重新提问。',
    profile_version_changed:'个人方向已变化，请确认当前资料后重新提问。',settings_changed:'材料或方向设置发生变化，请重新读取会话设置并核对后再发送；未继续使用旧设置。',
    cancelled_may_have_been_sent:'已停止回复。',legacy_queue_cancelled:'这条旧消息已停止等待，可以重新提问。',reply_already_running:'这条回复正在另一个连接中生成，请重新打开对话查看。',uncertain_after_restart:'服务重启后该请求结果不确定，未自动重复发送。',uncertain_request:'本问题存在请求记录，未重复发送。',
    daily_limit_reached:'今日共享模型额度已用完，本条消息没有进入等待队列。',model_credentials:'模型连接配置有误，请联系管理员。',model_balance:'模型账户余额不足，暂时无法回答。',model_rate_limited:'模型服务暂时繁忙，请稍后重新发送。',model_timeout:'模型响应超时，请重新提问。',model_network_error:'与模型的连接中断，请重新提问。',model_request_failed:'模型服务请求失败，请稍后重试。',model_invalid_response:'模型返回的内容无法读取，请重新提问。',model_output_truncated:'回复未完整生成，请尝试缩短问题。',
    message_capacity_start_new_conversation:'本会话已达到100条问题，请新建对话。',conversation_capacity:'会话已达到上限，请先删除不再需要的对话。'};
  return messages[code]??'操作暂时未完成，请稍后重试；不会自动重新发送问题。';
}
export type AssistantEvent={type:'turn'|'done';turn:Turn}|{type:'delta';text:string}|{type:'error';code:string};
export async function readAssistantStream(response:Response,onEvent:(event:AssistantEvent)=>void){
  if(!response.headers.get('content-type')?.startsWith('text/event-stream')||!response.body)throw new Error('无法读取回复连接。');
  const reader=response.body.getReader(),decoder=new TextDecoder();let buffer='',bytes=0,done=false,chars=0;
  function frame(raw:string){
    const data=raw.split('\n').filter(line=>line.startsWith('data:')).map(line=>line.slice(5).trimStart()).join('\n');if(!data)return;
    const value=object(JSON.parse(data));let event:AssistantEvent;
    if(value.type==='delta'){const delta=text(value.text,16000);chars+=[...delta].length;if(chars>16000)throw new Error('回复过长，连接已停止。');event={type:'delta',text:delta};}
    else if(value.type==='turn'||value.type==='done'){event={type:value.type,turn:parseTurn(value.turn)};if(value.type==='done')done=true;}
    else if(value.type==='error'){event={type:'error',code:text(value.code,100)};done=true;}
    else throw new Error('回复格式无效。');
    onEvent(event);
  }
  try{
    while(!done){const result=await reader.read();if(result.done)break;bytes+=result.value.byteLength;if(bytes>2*1024*1024)throw new Error('回复过长，连接已停止。');buffer+=decoder.decode(result.value,{stream:true});if(buffer.length>262144)throw new Error('回复格式无效。');let end;while(!done&&(end=buffer.indexOf('\n\n'))>=0){frame(buffer.slice(0,end).replaceAll('\r',''));buffer=buffer.slice(end+2);}}
    if(!done)throw new Error('回复连接中断，请重新打开对话查看已保存结果。');
  }finally{await reader.cancel().catch(()=>{});reader.releaseLock();}
}
export async function assistantStream(path:string,body:unknown,onEvent:(event:AssistantEvent)=>void,signal?:AbortSignal){
  const response=await fetch('/api/assistant/'+path,{method:'POST',cache:'no-store',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal:signal?AbortSignal.any([signal,AbortSignal.timeout(390000)]):AbortSignal.timeout(390000)});
  if(!response.ok){const value=await response.json();throw new Error(assistantMessage(value?.error?.code??''));}
  await readAssistantStream(response,onEvent);
}
export async function assistantRequest(path:string,method='GET',body?:unknown){
  const response=await fetch('/api/assistant/'+path,{method,cache:'no-store',credentials:'same-origin',...(body===undefined?{}:{headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}),signal:AbortSignal.timeout(50000)});
  const value=await response.json();if(!response.ok)throw new Error(assistantMessage(value?.error?.code??''));return value;
}
