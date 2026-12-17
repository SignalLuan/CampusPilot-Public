'use client';
import Link from 'next/link';
import {useEffect,useRef,useState} from 'react';
import {useRouter} from 'next/navigation';
import {useAuth} from './auth';
import {sessionIdentity} from '@/lib/auth-client';
import {saveImportSelection} from '@/lib/import-history';
import {pollImport,startImport,ImportRequestError} from '@/lib/import-client';
import type {ImportReport} from '@/lib/import-report';
import type {KeySource} from '@/lib/detail-favorites';
import {ImportedArticleDetail} from './imported-article-detail';

export function ImportedArticleReader({id,favoriteSources=[]}:{id:string;favoriteSources?:KeySource[]}){
  const {session,loading,error,reload}=useAuth();
  if(loading)return <p role="status">正在读取登录状态…</p>;
  if(error||!session)return <div role="alert"><p>{error||'暂时无法读取登录状态。'}</p><button className="button button-secondary" onClick={()=>void reload()}>重试</button></div>;
  if(session.mode==='accounts'&&!session.user)return <p>请先<Link className="text-link" href="/account">登录</Link>，再查看你导入的文章。</p>;
  return <Reader key={`${sessionIdentity(session)}:${id}`} id={id} owner={sessionIdentity(session)} favoriteSources={favoriteSources}/>;
}

function Reader({id,owner,favoriteSources}:{id:string;owner:string;favoriteSources:KeySource[]}){
  const router=useRouter();
  const mounted=useRef(true);
  useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;};},[]);
  const [report,setReport]=useState<ImportReport|null>(null),[error,setError]=useState<string|null>(null),[attempt,setAttempt]=useState(0),[regenerating,setRegenerating]=useState(false);
  useEffect(()=>{
    const controller=new AbortController();setError(null);
    pollImport(id,next=>{setReport(next);try{saveImportSelection(window.localStorage,owner,next.id);}catch{/* History remains on the server. */}},{signal:controller.signal}).catch(problem=>{if(!controller.signal.aborted)setError(problem instanceof ImportRequestError?problem.message:'无法读取文章，请重试。');});
    return()=>controller.abort();
  },[id,owner,attempt]);
  async function regenerate(){
    if(!report||regenerating)return;
    setRegenerating(true);setError(null);
    try{const next=await startImport(report.source_url);if(mounted.current)router.replace(`/import?id=${next.id}`);}
    catch(problem){if(mounted.current)setError(problem instanceof Error?problem.message:'重新导入失败，请重试。');}
    finally{if(mounted.current)setRegenerating(false);}
  }
  return <>{error&&<div role="alert"><p>{error}</p><button className="button button-secondary" onClick={()=>setAttempt(value=>value+1)}>重新读取已保存结果</button></div>}{report?<ImportedArticleDetail report={report} onRegenerate={()=>void regenerate()} regenerating={regenerating} favoriteSources={favoriteSources}/>:!error&&<p role="status">正在读取文章…</p>}</>;
}
