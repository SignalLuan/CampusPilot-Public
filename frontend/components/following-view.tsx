import Link from 'next/link';
import type {ReactNode,FormEvent} from 'react';
import type {AuthSession} from '@/lib/auth-client';
import {filterSources,type SharedSource,type SourceRequest} from '@/lib/following-client';
export function FollowingAccess({session,loading,error,review=false,children}:{session:AuthSession|null;loading:boolean;error:string|null;review?:boolean;children:ReactNode}){
  if(loading)return <p role="status">正在读取登录状态…</p>;
  if(!session)return <p role="alert">{error??'登录状态暂时无法读取，请刷新后重试。'}</p>;
  if(session.mode!=='accounts'||!session.user)return <div className="state-panel"><h2>登录后管理我的关注</h2><p>选择你关心的公开来源，或粘贴文章链接添加公众号。</p><Link href="/account" className="button button-primary">登录 / 注册</Link></div>;
  if(review&&session.user.role!=='admin')return <div className="state-panel"><h2>此页面仅供管理员处理来源申请</h2><Link className="text-link" href="/following">返回我的关注</Link></div>;
  return children;
}

export function FollowingSections({section,onChange}:{section:'sources'|'requests';onChange:(section:'sources'|'requests')=>void}){
  return <nav className="following-sections" aria-label="我的关注分块"><button type="button" aria-pressed={section==='sources'} onClick={()=>onChange('sources')}>可关注来源</button><button type="button" aria-pressed={section==='requests'} onClick={()=>onChange('requests')}>添加公众号</button></nav>;
}

export function SourceApplicationForm({busy,onSubmit}:{busy:boolean;onSubmit:(event:FormEvent<HTMLFormElement>)=>void}){
  return <form className="following-form" onSubmit={onSubmit}><fieldset disabled={busy}><legend className="visually-hidden">添加公众号</legend><label htmlFor="source-input">公众号文章链接<input id="source-input" name="source" inputMode="url" maxLength={2048} required placeholder="粘贴微信公众号文章链接" aria-describedby="source-input-help"/></label><p id="source-input-help" className="secondary-text">自动识别公众号并核验文章；核验通过后，请确认并关注。</p><details><summary>补充说明 <span>选填</span></summary><label htmlFor="source-note" className="visually-hidden">补充说明</label><textarea id="source-note" name="note" maxLength={500} rows={3}/></details><button className="button button-secondary" type="submit">识别并核验</button></fieldset></form>;
}
const labels={pending:'等待开始核验',awaiting_confirmation:'待你确认',connected:'已接入并关注',limited:'暂受限制',unavailable:'暂不可接入'};
export function SourceRequestCard({item,busy,onConfirm,onRecheck,onApprove,onConnect,followed=true}:{item:SourceRequest;followed?:boolean;busy:boolean;onConfirm:(id:string,sourceId:string)=>void;onRecheck?:(id:string)=>void;onApprove?:(id:string)=>void;onConnect?:(id:string)=>void}){
  const ready=item.registration_ready&&item.status==='pending';
  return <article className="following-request"><div className="following-row-heading"><h3>{item.name}</h3><span className="following-status">{ready?'待你接入':item.status==='pending'&&item.verification?verificationLabels[item.verification.state]:labels[item.status]}</span></div>
    {item.url&&<a className="text-link following-url" href={item.url} target="_blank" rel="noopener noreferrer">{item.url}</a>}{item.note&&<p>{item.note}</p>}
    <p>{ready?'已读取公开文章并识别公众号，核对名称后即可自行接入。':item.message}</p>{onConnect&&ready&&<p><button className="button button-primary" type="button" disabled={busy} onClick={()=>onConnect(item.id)}>接入并关注</button></p>}{onApprove&&ready&&!onConnect&&<p><button className="button button-primary" type="button" disabled={busy} onClick={()=>onApprove(item.id)}>同意接入</button></p>}<SourceVerificationStatus item={item} busy={busy} onRecheck={onRecheck}/>
    {item.status==='awaiting_confirmation'&&item.candidate&&<div className="following-candidate"><strong>请核对对应的公开来源</strong><h4>{item.candidate.name}</h4><a className="text-link following-url" href={item.candidate.url} target="_blank" rel="noopener noreferrer">{item.candidate.url}</a><p>{item.candidate.note}</p>{item.candidate.status==='limited'&&<p>该来源目前访问受限。</p>}<p>确认后会关注这个来源；以上对应关系未经你确认不会自动添加。</p><button className="button button-primary" type="button" disabled={busy} onClick={()=>onConfirm(item.id,item.candidate!.id)}>确认并关注</button></div>}
    {item.status==='connected'&&!followed&&onConnect&&<p><button type="button" className="button button-secondary" disabled={busy} onClick={()=>onConnect(item.id)}>重新关注</button></p>}
    {item.status==='connected'&&<p className="secondary-text">接入记录已保存。勾选关注的来源会用于个人推荐；后台每小时检查可发现的公开文章，可能漏推。</p>}
  </article>;
}

const verificationLabels={queued:'等待开始核验',checking:'核验中',verified:'核验已完成',needs_link:'需要公开链接',needs_review:'需核对名称或链接',limited:'核验受限',failed:'核验未完成'};
export function SourceVerificationStatus({item,busy=false,onRecheck}:{item:SourceRequest;busy?:boolean;onRecheck?:(id:string)=>void}){
  const verification=item.verification,collection=item.collection_state??(item.status==='connected'?'shared':'not_started');
  const ready=item.registration_ready&&item.status==='pending';
  const formatTime=(value:string)=>{const date=new Date(value);return Number.isFinite(date.getTime())?date.toLocaleString('zh-CN',{hour12:false}):value;};
  return <div className="source-verification"><section aria-label="来源核验"><strong>来源核验 · {ready?'可自行接入':verification?verificationLabels[verification.state]:'等待开始核验'}</strong><p>{ready?'文章已读到，请核对上方公众号名称后点击“接入并关注”。':verification?.message??'核验结果会在此更新；核验与公告定时采集分开进行。'}</p>
    {verification?.checked_at&&<p className="secondary-text">最近核验：{verification.checked_at}</p>}
    {!!verification?.evidence.length&&<ul className="verification-evidence">{verification.evidence.map((e,index)=><li key={e.url+index}><a className="text-link following-url" href={e.url} target="_blank" rel="noopener noreferrer">{e.title||e.url}</a></li>)}</ul>}
    {verification?.state==='needs_link'&&<p>{onRecheck?<>可以直接补充一篇文章链接，无需再填名称。<a className="text-link" href="#source-input">输入文章链接</a></>:'需要申请者补充公开文章或网站链接。'}</p>}
    {onRecheck&&verification&&['needs_link','needs_review','limited','failed'].includes(verification.state)&&<button className="text-link" type="button" disabled={busy} onClick={()=>onRecheck(item.id)}>重新核验</button>}
  </section><p aria-label="公告采集" className="secondary-text">公告采集 · {{shared:'复用共享采集',not_started:'尚未开始采集',queued:'已排队，等待采集',collected:'已采集文章',failed:'本次采集未完成'}[collection]}</p>{item.monitoring&&<section aria-label="公开更新检查"><strong>公开更新检查 · {item.monitoring.discovery_state==='limited'?'暂受限制':item.monitoring.discovery_state==='waiting'?'等待首次检查':'定期检查'}</strong>{item.monitoring.backfill_state&&<p className="following-backfill-state">历史补查 · {{waiting:'等待检查',retrying:'读取未完成，将重试',limited:'访问受限',checked:'已检查可发现内容'}[item.monitoring.backfill_state]}</p>}<p>{item.monitoring.message}</p>{item.monitoring.window_start_at&&<p className="secondary-text">检查起点：{formatTime(item.monitoring.window_start_at)}</p>}<p className="secondary-text">已采集 {item.monitoring.article_count} 篇{item.monitoring.last_checked_at&&<> · 最近检查：{formatTime(item.monitoring.last_checked_at)}</>}{item.monitoring.next_check_at&&<> · 下次检查：{formatTime(item.monitoring.next_check_at)}</>}</p></section>}</div>;
}
export function SourceDirectoryFields({sources,selected,query,busy,onQuery,onSelected,onSave,onDelete}:{onDelete?:(source:SharedSource)=>void;sources:SharedSource[];selected:string[];query:string;busy:boolean;onQuery:(value:string)=>void;onSelected:(ids:string[])=>void;onSave:(ids:string[])=>void}){
  const visible=filterSources(sources,query);
  return <form onSubmit={event=>{event.preventDefault();onSave([...selected]);}}><fieldset disabled={busy}><legend className="visually-hidden">选择公开来源</legend>
    <div className="following-source-search"><label htmlFor="source-search">搜索公开来源<input id="source-search" type="search" value={query} maxLength={200} onChange={event=>onQuery(event.target.value)} placeholder="名称、公众号、网站或链接"/></label>{query&&<button className="text-link" type="button" onClick={()=>onQuery('')}>清除搜索</button>}<p role="status">显示 {visible.length} / {sources.length} 个来源 · 已选 {selected.length} 个</p></div>
    {visible.length?visible.map(source=><div className="following-source-row" key={source.id}><label className="following-source"><input type="checkbox" checked={selected.includes(source.id)} onChange={event=>onSelected(event.target.checked?[...selected,source.id]:selected.filter(id=>id!==source.id))}/><span><strong>{source.name}</strong><span className="following-source-kind">{source.kind==='wechat'?'公众号':source.kind==='website'?'网站':'公众号与网站'}{source.status==='limited'?' · 访问受限':''}</span><span className="following-source-note">{source.note}</span></span></label>{onDelete&&<button type="button" className="text-link following-source-delete" aria-label={`从我的列表删除${source.name}`} onClick={()=>onDelete(source)}>删除</button>}</div>):<p>{query.trim()?'没有匹配的来源，请尝试其他名称或清除搜索。':'暂时没有可关注的来源。'}</p>}
    <button className="button button-primary" disabled={busy} type="submit">{busy?'正在保存…':'保存关注'}</button>
  </fieldset></form>;
}
