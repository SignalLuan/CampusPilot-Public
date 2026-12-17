'use client';
import Link from 'next/link';
import {useEffect,useRef,useState} from 'react';
import {guideSteps,guideSeen,markGuideSeen} from '@/lib/user-journey';
import {GuideDemo} from '@/components/guide-demo';

export function WelcomeGuide({userId}:{userId:string}){
  const dialog=useRef<HTMLDialogElement>(null);
  const [show,setShow]=useState(false),[page,setPage]=useState(0);
  useEffect(()=>{let seen=false;try{seen=guideSeen(window.localStorage,userId);}catch{}setShow(!seen);},[userId]);
  useEffect(()=>{if(show&&!dialog.current?.open)dialog.current?.showModal();else if(!show&&dialog.current?.open)dialog.current.close();},[show]);
  useEffect(()=>{if(show&&dialog.current)dialog.current.scrollTop=0;},[page,show]);
  function finish(){try{markGuideSeen(window.localStorage,userId);}catch{}setShow(false);}
  const step=guideSteps[page];
  if(!show)return null;
  return <dialog ref={dialog} className="welcome-guide" aria-labelledby="guide-title" aria-describedby="guide-description" onCancel={event=>{event.preventDefault();finish();}}>
    <div className="guide-top"><span>初次使用 · {page+1} / {guideSteps.length}</span><button type="button" className="text-link" onClick={finish}>跳过引导</button></div>
    <nav className="guide-page-jumps" aria-label="跳到功能介绍">{guideSteps.map((item,index)=><button key={item.id} type="button" aria-label={`第 ${index+1} 页：${item.title}`} aria-current={page===index?'step':undefined} onClick={()=>setPage(index)}>{index+1}. {item.title}</button>)}</nav>
    <div className="guide-content"><h2 id="guide-title">{step.title}</h2><p id="guide-description">{step.description}</p><GuideDemo key={step.id} feature={step.id} title={step.title}/><Link href={step.href} className="text-link guide-feature-link" onClick={finish}>{step.action} →</Link></div>
    <div className="guide-actions"><button type="button" className="button button-secondary" disabled={page===0} onClick={()=>setPage(value=>Math.max(0,value-1))}>上一页</button><button type="button" className="button button-primary" onClick={()=>page===guideSteps.length-1?finish():setPage(value=>Math.min(guideSteps.length-1,value+1))}>{page===guideSteps.length-1?'开始使用':'下一页'}</button></div>
    <p className="guide-help-note">以后可从<Link href="/help" onClick={finish}>使用帮助</Link>重新查看。</p>
  </dialog>;
}
