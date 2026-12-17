"use client";
import {useCallback,useEffect,useRef,useState,type FormEvent} from "react";
import {useRouter} from 'next/navigation';
import {pollImport,startImport,ImportRequestError} from "@/lib/import-client";
import {isImportId,importPresentation,type ImportReport} from "@/lib/import-report";
import {ImportedArticleDetail} from "./imported-article-detail";
import Link from 'next/link';
import {useAuth} from './auth';
import {readImportHistory,saveImportSelection,type ImportHistoryItem,type ImportHistoryPage} from '@/lib/import-history';
import {ImportHistory} from './import-history';

function remember(owner:string,id:string){try{saveImportSelection(window.localStorage,owner,id);}catch{/* Server history remains available when browser storage is blocked. */}}

export function ImportWorkspace({initialId}:{initialId:string|null}) {
  const {session,loading,error,reload}=useAuth();
  if(loading)return <p role="status">正在读取登录状态…</p>;
  if(error||!session)return <div role="alert"><p>{error||'暂时无法读取登录状态。'}</p><button type="button" className="button button-secondary" onClick={()=>void reload()}>重试</button></div>;
  if(session.mode==='accounts'&&!session.user)return <><p>请先<Link className="text-link" href="/account">登录</Link>，再导入公告。导入记录仅本人可见。</p>{initialId&&<ImportEditor key="public" owner="anonymous" initialId={initialId} canImport={false}/>}</>;
  return <ImportEditor key={session.user?.id??'local'} owner={session.user?.id??'local'} initialId={initialId}/>;
}

function ImportEditor({initialId,owner,canImport=true}:{initialId:string|null;owner:string;canImport?:boolean}) {
  const router=useRouter();
  const [url,setUrl]=useState("");
  const [report,setReport]=useState<ImportReport|null>(null);
  const [activeId,setActiveId]=useState<string|null>(initialId);
  const [attempt,setAttempt]=useState(0);
  const [submitting,setSubmitting]=useState(false);
  const [loading,setLoading]=useState(Boolean(initialId));
  const [error,setError]=useState<string|null>(null);
  const [history,setHistory]=useState<ImportHistoryPage|null>(null),[historyOffset,setHistoryOffset]=useState(0),[historyAttempt,setHistoryAttempt]=useState(0),[historyLoading,setHistoryLoading]=useState(true),[historyError,setHistoryError]=useState<string|null>(null);
  const active=useRef(initialId),mounted=useRef(true),draftEdited=useRef(false);
  useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;};},[]);
  const select=useCallback((id:string,sourceUrl?:string)=>{
    if(!isImportId(id))return;
    active.current=id;draftEdited.current=false;setActiveId(id);setError(null);
    if(sourceUrl!==undefined){setUrl(sourceUrl);if(canImport)remember(owner,id);}
    router.replace(`/import?id=${encodeURIComponent(id)}`,{scroll:false});
  },[router,owner,canImport]);
  useEffect(()=>{
    if(initialId){
      if(active.current!==initialId){active.current=initialId;draftEdited.current=false;setActiveId(initialId);setReport(null);setUrl('');setError(null);}
    }
  },[initialId]);
  useEffect(()=>{
    if(!canImport)return;
    let disposed=false,controller:AbortController|null=null;
    async function refresh(){
      controller?.abort();const current=new AbortController();controller=current;setHistoryLoading(true);
      try{
        const next=await readImportHistory(historyOffset,current.signal);
        if(disposed||current.signal.aborted)return;
        setHistory(next);setHistoryError(null);
      }catch(problem){if(!disposed&&!current.signal.aborted)setHistoryError(problem instanceof ImportRequestError?problem.message:'暂时无法读取导入记录，已有报告仍保留。');}
      finally{if(!disposed&&!current.signal.aborted)setHistoryLoading(false);}
    }
    void refresh();const timer=setInterval(()=>{if(document.visibilityState==='visible')void refresh();},5000);
    return()=>{disposed=true;controller?.abort();clearInterval(timer);};
  },[canImport,historyOffset,historyAttempt]);
  useEffect(()=>{
    if(!activeId)return;
    if(!isImportId(activeId)){setError("导入记录编号无效，请核对报告链接。");setLoading(false);return;}
    const controller=new AbortController();setLoading(true);setError(null);setReport(previous=>previous?.id===activeId?previous:null);
    pollImport(activeId,next=>{setReport(next);setLoading(false);if(!draftEdited.current)setUrl(next.source_url);if(canImport){remember(owner,next.id);}},{signal:controller.signal}).catch(error=>{
      if(!controller.signal.aborted){setLoading(false);setError(error instanceof ImportRequestError ? error.message : "无法读取导入记录，请重试。");}
    });
    return ()=>controller.abort();
  },[activeId,attempt,owner,canImport]);
  async function createImport(sourceUrl:string) {
    if(submitting||!canImport)return;
    setSubmitting(true);setError(null);
    try {
      // The accepted server job belongs to the account, not this mounted page.
      const next=await startImport(sourceUrl);
      remember(owner,next.id);
      if(!mounted.current)return;
      setReport(next);select(next.id,next.source_url);setAttempt(value=>value+1);setHistoryOffset(0);setHistoryAttempt(value=>value+1);
    } catch(error) {if(mounted.current)setError(error instanceof ImportRequestError ? error.message : "未能启动导入，请稍后重试。");}
    finally {if(mounted.current)setSubmitting(false);}
  }
  async function submit(event:FormEvent<HTMLFormElement>) {event.preventDefault();await createImport(url.trim());}
  const running=Boolean(report && importPresentation(report).poll && !error);
  return <div className="import-workspace">{canImport&&<form className="import-form" onSubmit={submit}>
    <label htmlFor="import-url">公告链接</label>
    <div className="import-input-row">
      <input id="import-url" name="url" type="url" inputMode="url" maxLength={4096} placeholder="粘贴微信文章或支持的官网链接" value={url} onChange={event=>{draftEdited.current=true;setUrl(event.target.value);}} required aria-describedby="import-url-help"/>
      <button className="button button-primary" type="submit" disabled={submitting||running||loading}>{submitting ? "正在提交…" : running ? "当前导入进行中…" : "导入并整理"}</button>
    </div>
    <p id="import-url-help" className="secondary-text">自动保存，可稍后从导入记录继续查看</p>
    <details className="import-link-support">
      <summary>支持哪些链接？</summary>
      <p>支持微信公众号文章链接与允许范围内的中山大学公开 HTTPS 页面。整理正文、图片中的文字与附件，生成有原文依据的报告。AI 辅助整理，内容请对照原文核实。</p>
    </details>
  </form>}
    <div role="status" aria-live="polite" className="import-progress">{submitting ? "正在建立导入记录，请稍候。" : loading ? "正在回读已保存的导入记录…" : running ? (report?.body.status === "read" && report.activity?.status === "pending" ? "正在整理正文和图片文字，生成活动信息报告。页面会自动读取最新结果。" : "正在读取正文、附件与图片文字。页面会自动读取最新结果。") : report ? importPresentation(report).status : "输入公开网址开始导入。"}</div>
    {error && <div className="import-error" role="alert"><p>{error}</p>{report && <p>下方保留上次保存的快照；当前状态尚未刷新，不能据此确认读取已完成。</p>}{activeId && isImportId(activeId) && <button type="button" className="button button-secondary" onClick={()=>setAttempt(value=>value+1)}>重新读取已保存结果</button>}</div>}
    {activeId && isImportId(activeId) && <p className="import-permalink">报告链接：<a className="text-link" href={`/import?id=${encodeURIComponent(activeId)}`}>打开此报告，刷新后继续查看</a><span className="secondary-text"> · 可从导入记录重新打开</span>{canImport&&<> · <a className="text-link" href="#import-history-title">查看我的导入记录</a></>}</p>}
    {report && <ImportedArticleDetail report={report} regenerating={submitting} onRegenerate={canImport?()=>{setUrl(report.source_url);void createImport(report.source_url);}:undefined}/>}
    {canImport&&<ImportHistory page={history} loading={historyLoading} error={historyError} offset={historyOffset} activeId={activeId} onSelect={(item:ImportHistoryItem)=>select(item.id,item.source_url)} onPage={setHistoryOffset} onRefresh={()=>setHistoryAttempt(value=>value+1)}/>}
  </div>;
}
