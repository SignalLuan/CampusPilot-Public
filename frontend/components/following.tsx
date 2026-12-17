'use client';
import Link from 'next/link';
import {ConfirmDialog} from './confirm-dialog';
import {useCallback,useEffect,useRef,useState,type FormEvent} from 'react';
import {expireSession,useAuth} from './auth';
import {FollowingAccess,FollowingSections,SourceApplicationForm,SourceDirectoryFields,SourceRequestCard,SourceVerificationStatus} from './following-view';
import {startSourceRequestPolling} from '@/lib/following-poll';
import {followingFailureMessage,sourceRequestFromInput,buildReviewDecision,parseFollows,parseSourceDirectory,parseSourceRequests,type SharedSource,type SourceRequest} from '@/lib/following-client';
async function call(action:string,method='GET',body?:unknown):Promise<unknown>{
  const response=await fetch('/api/following/'+action,{method,cache:'no-store',signal:AbortSignal.timeout(15000),...(body===undefined?{}:{headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})});
  if(response.status===401){expireSession();throw new Error('登录已失效，请重新登录。');}
  if(!response.ok)throw new Error(followingFailureMessage(response.status));
  return response.json();
}
export function FollowingPage({review=false}:{review?:boolean}){
  const {session,loading:authLoading,error:authError}=useAuth();
  const allowed=session?.mode==='accounts'&&!!session.user&&(!review||session.user.role==='admin');
  const [sources,setSources]=useState<SharedSource[]>([]),[selected,setSelected]=useState<string[]>([]),[requests,setRequests]=useState<SourceRequest[]>([]);
  const [query,setQuery]=useState('');
  const [deleteTarget,setDeleteTarget]=useState<SharedSource|null>(null);
  const [section,setSection]=useState<'sources'|'requests'>('sources');
  useEffect(()=>{const update=()=>setSection(['#requests','#source-input','#source-url'].includes(window.location.hash)?'requests':'sources');update();window.addEventListener('hashchange',update);return()=>window.removeEventListener('hashchange',update);},[]);
  function changeSection(next:'sources'|'requests'){setSection(next);window.history.replaceState(window.history.state,'','#'+next);}
  const [loading,setLoading]=useState(true),[busy,setBusy]=useState(false),[error,setError]=useState(''),[message,setMessage]=useState('');
  const epoch=useRef(0),writing=useRef(false);
  const reload=useCallback(async()=>{
    const current=++epoch.current;if(!allowed){setSources([]);setSelected([]);setRequests([]);setLoading(false);return;}setLoading(true);setError('');
    try{
      const values=await Promise.all([call(review?'sources':'directory'),call(review?'review':'requests'),...(review?[]:[call('follows')])]);
      const directory=parseSourceDirectory(values[0]),items=parseSourceRequests(values[1],review),follows=review?[]:parseFollows(values[2]).source_ids;
      if(current===epoch.current){setSources(directory.sources);setRequests(items);setSelected(follows);}
    }catch(e){if(current===epoch.current){setError(e instanceof Error?e.message:'读取失败，请重试。');setRequests([]);setSources([]);}}
    finally{if(current===epoch.current)setLoading(false);}
  },[allowed,review]);
  useEffect(()=>{void reload();return()=>{epoch.current++;};},[reload]);
  useEffect(()=>{
    if(!allowed||loading||busy)return;const current=epoch.current;
    return startSourceRequestPolling({initial:requests,read:async()=>parseSourceRequests(await call(review?'review':'requests'),review),onUpdate:items=>{if(current===epoch.current)setRequests(items);},onError:e=>{if(current===epoch.current)setError(e instanceof Error?e.message:'核验状态暂时无法读取，请重试。');}});
  },[allowed,loading,busy,requests,review]);
  async function write(action:string,method:string,body:unknown,success:string){
    if(writing.current)return;writing.current=true;setBusy(true);setError('');setMessage('');const current=epoch.current;
    try{const value=await call(action,method,body);if(current!==epoch.current)return false;if(action==='approve'||action==='connect'){setMessage(success);await reload();return true;}if(action==='follows')setSelected(parseFollows(value).source_ids);else setRequests(parseSourceRequests(value,review));
      if(action==='confirm'){const follows=parseFollows(await call('follows'));if(current===epoch.current)setSelected(follows.source_ids);}
      if(current===epoch.current)setMessage(success);return true;
    }catch(e){if(current===epoch.current)setError(e instanceof Error?e.message:'保存失败，请重试。');return false;}
    finally{writing.current=false;if(current===epoch.current||action==='approve'||action==='connect')setBusy(false);}
  }
  async function removeSource(source:SharedSource):Promise<void>{
    if(writing.current)throw new Error('正在保存，请稍后再试。');
    writing.current=true;setBusy(true);setMessage('');const current=epoch.current;
    try{
      const directory=parseSourceDirectory(await call('directory','DELETE',{source_id:source.id}));
      if(current!==epoch.current)return;
      setSources(directory.sources);setSelected(ids=>ids.filter(id=>id!==source.id));
      setMessage('已从我的列表删除，已关注的来源也已取消关注。');
    }finally{writing.current=false;if(current===epoch.current)setBusy(false);}
  }
  async function submit(event:FormEvent<HTMLFormElement>){event.preventDefault();setError('');setMessage('');const form=event.currentTarget,data=new FormData(form);try{const body=sourceRequestFromInput(String(data.get('source')??''),String(data.get('note')??''));if(await write('requests','POST',body,'已提交公众号文章链接，识别并核验后可确认关注。'))form.reset();}catch(e){setError(e instanceof Error?e.message:'请检查输入内容。');}}
  return <main id="main" className="page-shell following-page"><section className="following-heading"><div><h1>{review?'来源申请处理':'我的关注'}</h1></div>{session?.user?.role==='admin'&&!review&&<Link className="text-link" href="/following/review">处理来源申请 →</Link>}{review&&<Link className="text-link" href="/following">← 我的关注</Link>}</section>
    <FollowingAccess session={session} loading={authLoading} error={authError} review={review}>
      {!review&&<FollowingSections section={section} onChange={changeSection}/>}
      {error&&<p className="direction-notice" role="alert">{error} <button type="button" className="text-link" disabled={busy} onClick={()=>void reload()}>重新读取</button></p>}{message&&<p className="direction-notice" role="status">{message}</p>}
      {loading?<p role="status">正在读取关注来源…</p>:review?<section className="following-section"><h2>待处理与历史申请</h2><p className="secondary-text">已读到正文且名称一致的新公众号可同意接入；已有来源也可选择对应关系。申请者确认后加入个人关注。</p>{requests.length?requests.map(item=><ReviewCard key={item.id} item={item} sources={sources} busy={busy} onApprove={id=>void write('approve','POST',{request_id:id},'已同意接入并登记来源，采集已排队；请申请者确认关注。')} onReview={(body)=>void write('review','PUT',body,'处理结果已保存。对应来源仍需申请者确认。')}/>):<p>暂无来源申请。</p>}</section>:<>
        <section className="following-section" hidden={section!=='sources'}><div className="following-row-heading"><h2>可关注的公开来源</h2><span>{selected.length} 个已选</span></div><p className="secondary-text">这些来源由后台共享维护。新账号不会自动关注；请选择你关心的来源。公开公告仍可在“发现机会”中查阅。</p>
          <SourceDirectoryFields onDelete={setDeleteTarget} sources={sources} selected={selected} query={query} busy={busy} onQuery={setQuery} onSelected={setSelected} onSave={ids=>void write('follows','PUT',{source_ids:ids},'关注已保存。新关注的公众号将尝试补读近一个月，之后定期更新；可在采集状态查看进展。')}/>
        </section>
        <div hidden={section!=='requests'}><section className="following-section"><h2>添加公众号</h2><SourceApplicationForm busy={busy} onSubmit={submit}/></section>
        <section className="following-section"><h2>我的接入记录</h2>{requests.length?requests.map(item=><SourceRequestCard key={item.id} item={item} busy={busy} followed={!!item.source_id&&selected.includes(item.source_id)} onConfirm={(id,sourceId)=>void write('confirm','POST',{request_id:id,source_id:sourceId},'已确认对应来源并添加关注。')} onConnect={id=>void write('connect','POST',{request_id:id},'已接入并关注，后台将定期检查公开更新。')} onRecheck={id=>void write('recheck','POST',{request_id:id},'已重新排队核验，无需等待定时公告采集。')}/>):<p className="secondary-text">还没有申请。已有来源可在“可关注来源”中选择关注。</p>}</section></div>
      </>}
    </FollowingAccess>
    {deleteTarget&&<ConfirmDialog key={deleteTarget.id} title="从我的列表删除？" itemName={deleteTarget.name} description="仅从你的可关注列表移除，并取消对此来源的关注。其他用户和已采集文章不受影响；以后可通过文章链接重新添加。" confirmLabel="确认删除" onConfirm={()=>removeSource(deleteTarget)} onClose={()=>setDeleteTarget(null)}/>}
  </main>;
}
function ReviewCard({item,sources,busy,onReview,onApprove}:{item:SourceRequest;sources:SharedSource[];busy:boolean;onReview:(body:unknown)=>void;onApprove:(id:string)=>void}){
  const [status,setStatus]=useState<'awaiting_confirmation'|'limited'|'unavailable'>('awaiting_confirmation'),[sourceId,setSourceId]=useState(item.source_id??''),[message,setMessage]=useState(item.message);
  function submit(event:FormEvent){event.preventDefault();onReview(buildReviewDecision(item.id,status,sourceId,message));}
  return <article className="following-request"><h3>{item.name}</h3><p>申请者：{item.username??'未提供'} · {item.status}</p>{item.url&&<a className="text-link following-url" href={item.url} target="_blank" rel="noopener noreferrer">{item.url}</a>}{item.note&&<p>{item.note}</p>}{item.registration_ready&&<p><button className="button button-primary" type="button" disabled={busy} onClick={()=>onApprove(item.id)}>同意接入</button></p>}<SourceVerificationStatus item={item}/>
    {item.status==='connected'?<p>申请者已确认接入，无需重复处理。</p>:<form className="following-form" onSubmit={submit}><fieldset disabled={busy}><legend className="visually-hidden">处理此申请</legend><label>处理状态<select value={status} onChange={e=>setStatus(e.target.value as typeof status)}><option value="awaiting_confirmation">找到对应来源，请申请者确认</option><option value="limited">目前受限</option><option value="unavailable">暂不可接入</option></select></label><label>已有核验来源<select value={sourceId} required={status==='awaiting_confirmation'} onChange={e=>setSourceId(e.target.value)}><option value="">请选择已有来源</option>{sources.map(source=><option key={source.id} value={source.id}>{source.name}</option>)}</select></label><label>给申请者的说明<textarea value={message} maxLength={500} rows={2} onChange={e=>setMessage(e.target.value)}/></label><button className="button button-secondary" type="submit">保存处理结果</button></fieldset></form>}
  </article>;
}
