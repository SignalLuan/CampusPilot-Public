'use client';

import {useEffect,useRef,useState} from 'react';
import {createGuideVideoPlayer,guideVideoAssets,type GuideFeature,type GuideVideoState} from '@/lib/guide-demo';
import {guideSteps} from '@/lib/user-journey';

function GuideVideo({feature,title}:{feature:GuideFeature;title:string}){
  const video=useRef<HTMLVideoElement>(null);
  const phone=useRef<HTMLDivElement>(null);
  const mediaFailed=useRef(false);
  const controller=useRef<ReturnType<typeof createGuideVideoPlayer>|null>(null);
  const [state,setState]=useState<GuideVideoState>({status:'paused'});
  const assets=guideVideoAssets(feature);
  const [buffering,setBuffering]=useState(false);
  useEffect(()=>{
    const element=video.current,frame=phone.current;
    if(!element||!frame)return;
    const player=createGuideVideoPlayer(element,setState);
    controller.current=player;
    if(element.error||mediaFailed.current)player.fail();
    const motion=window.matchMedia('(prefers-reduced-motion: reduce)');
    let inView=false;
    function update(){player.environment({inView,pageVisible:document.visibilityState==='visible',reducedMotion:motion.matches});}
    const observer=new IntersectionObserver(entries=>{
      inView=entries.some(entry=>entry.isIntersecting&&entry.intersectionRatio>=0.01);
      update();
    },{threshold:[0,0.01]});
    observer.observe(frame);
    document.addEventListener('visibilitychange',update);
    motion.addEventListener('change',update);
    update();
    return ()=>{
      observer.disconnect();document.removeEventListener('visibilitychange',update);motion.removeEventListener('change',update);
      player.dispose();controller.current=null;
    };
  },[]);
  const failed=state.status==='error',playing=state.status==='playing'||state.status==='loading';
  return <figure className="guide-video">
    <figcaption>功能动画 · 示例内容</figcaption>
    <div className="guide-video-phone" ref={phone}>
      <span className="guide-video-speaker" aria-hidden="true"/>
      <div className="guide-video-screen">
        <video ref={video} poster={assets.mobilePoster} muted autoPlay={false} playsInline loop preload="auto" aria-label={`${title}功能动画，示例内容`} onWaiting={()=>setBuffering(true)} onStalled={()=>setBuffering(true)} onPlaying={()=>setBuffering(false)} onCanPlay={()=>setBuffering(false)} onError={event=>{
          // A skipped or failed first source can still fall back to the next one.
          if(event.target===event.currentTarget||event.target===event.currentTarget.lastElementChild){mediaFailed.current=true;controller.current?.fail();}
        }} disablePictureInPicture>
          <source src={assets.mobileSrc} media="(max-width: 800px)" type="video/mp4"/>
          <source src={assets.src} type="video/mp4"/>
        </video>
        {!failed&&(state.status==='loading'||(state.status==='playing'&&buffering))&&<span className="guide-video-buffering" role="status">正在加载动画…</span>}
        {failed?<div className="guide-video-overlay" role="status"><span>视频暂未加载</span><button type="button" onClick={()=>controller.current?.retry()}>重试</button></div>:state.status==='blocked'?<div className="guide-video-overlay"><button type="button" onClick={()=>controller.current?.play()}>点击播放</button></div>:null}
      </div>
      <span className="guide-video-home" aria-hidden="true"/>
    </div>
    <div className="guide-video-controls" aria-label={`${title}动画播放控制`}>
      <button type="button" disabled={failed} onClick={()=>playing?controller.current?.pause():controller.current?.play()} aria-label={playing?'暂停动画':'播放动画'}>{playing?'暂停':'播放'}</button>
      <button type="button" disabled={failed} onClick={()=>controller.current?.replay()}>重播</button>
    </div>
  </figure>;
}

export function GuideDemo({feature,title}:{feature?:GuideFeature;title?:string}){
  const [selected,setSelected]=useState<GuideFeature>('direction');
  const active=feature??selected;
  const activeTitle=title??guideSteps.find(step=>step.id===active)!.title;
  return <div className="guide-video-demo">
    {!feature?<><nav className="guide-video-features" aria-label="选择功能动画">{guideSteps.map(step=><button key={step.id} type="button" aria-pressed={active===step.id} onClick={()=>setSelected(step.id)}>{step.title}</button>)}</nav><h3 className="guide-video-title">{activeTitle}</h3></>:null}
    <GuideVideo key={active} feature={active} title={activeTitle}/>
  </div>;
}
