'use client';
import Link from 'next/link';
import {AccountNav,useAuth} from './auth';
import {usePathname,useRouter} from 'next/navigation';
import {useEffect,useRef,useState,type ReactNode,type KeyboardEvent} from 'react';
import {mainNavigation,toolNavigation,navigationActive,pageName,readSidebarPreference,saveSidebarPreference} from '@/lib/navigation';
import {WelcomeGuide} from './welcome-guide';

export function AppIcon({name}:{name:string}){
  const paths:Record<string,ReactNode>={
    home:<><path d="m3 10 9-7 9 7v10H3V10Z"/><path d="M9 20v-7h6v7"/></>,
    search:<><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4 4"/></>,
    saved:<path d="M6 3h12v18l-6-4-6 4V3Z"/>,
    sync:<><path d="M20 7v5h-5M4 17v-5h5"/><path d="M5 7a8 8 0 0 1 13-2l2 2M4 17l2 2a8 8 0 0 0 13-2"/></>,
    add:<path d="M12 4v16M4 12h16"/>,
    compass:<><circle cx="12" cy="12" r="9"/><path d="m16 8-2.5 5.5L8 16l2.5-5.5L16 8Z"/></>,
    panel:<><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/></>,
    menu:<path d="M4 6h16M4 12h16M4 18h16"/>,
    close:<path d="m6 6 12 12M18 6 6 18"/>,
    edit:<><path d="m15 4 5 5-11 11H4v-5L15 4Z"/><path d="m12 7 5 5"/></>,
    spark:<path d="m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5L12 3Z"/>,
  };
  return <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">{paths[name]??paths.compass}</svg>;
}

export function AppShell({children}:{children:ReactNode}){
  const path=usePathname();
  const router=useRouter();
  const {session,loading,error,reload}=useAuth();
  const [collapsed,setCollapsed]=useState(false),[mobile,setMobile]=useState(false),[open,setOpen]=useState(false);
  const [chatCollapsed,setChatCollapsed]=useState(true);
  const chatPage=path==='/assistant',isCollapsed=chatPage?chatCollapsed:collapsed;
  const toggleRef=useRef<HTMLButtonElement>(null),sidebarRef=useRef<HTMLElement>(null);
  useEffect(()=>{
    try{setCollapsed(readSidebarPreference(window.localStorage));}catch{/* Browser can deny optional storage access. */}
    const query=window.matchMedia('(max-width: 800px)');
    const update=()=>{setMobile(query.matches);if(!query.matches)setOpen(false);};
    update();query.addEventListener('change',update);return()=>query.removeEventListener('change',update);
  },[]);
  useEffect(()=>{setOpen(false);},[path]);
  const entryPage=path==='/account'||path==='/help';
  const guest=session?.mode==='accounts'&&!session.user;
  useEffect(()=>{
    if(!entryPage&&!loading&&guest){
      const next=window.location.pathname+window.location.search;
      router.replace('/account'+(next==='/'?'':'?next='+encodeURIComponent(next)));
    }
  },[entryPage,loading,guest,path,router]);
  useEffect(()=>{
    if(!mobile||!open)return;
    const previous=document.body.style.overflow;document.body.style.overflow='hidden';
    sidebarRef.current?.querySelector<HTMLButtonElement>('.app-sidebar-close')?.focus();
    const escape=(e:globalThis.KeyboardEvent)=>{if(e.key==='Escape')setOpen(false);};
    document.addEventListener('keydown',escape);
    return()=>{document.body.style.overflow=previous;document.removeEventListener('keydown',escape);toggleRef.current?.focus();};
  },[mobile,open]);
  function toggle(){
    if(mobile){setOpen(v=>!v);return;}
    if(chatPage){setChatCollapsed(v=>!v);return;}
    const next=!collapsed;setCollapsed(next);
    try{saveSidebarPreference(window.localStorage,next);}catch{/* Navigation is still usable without persistence. */}
  }
  function trap(event:KeyboardEvent<HTMLElement>){
    if(!mobile||!open||event.key!=='Tab')return;
    const nodes=[...sidebarRef.current!.querySelectorAll<HTMLElement>('a,button')].filter(el=>el.offsetParent!==null);
    const first=nodes[0],last=nodes[nodes.length-1];
    if(event.shiftKey&&document.activeElement===first){event.preventDefault();last?.focus();}
    else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first?.focus();}
  }
  const toggleLabel=mobile?(open?'关闭导航菜单':'打开导航菜单'):(isCollapsed?'展开侧边栏':'收起侧边栏');
  if(entryPage&&!session?.user)return <div className="app-shell entry-shell"><header className="entry-brand"><Link href="/account">CampusPilot</Link><Link href="/help">使用帮助</Link></header>{children}</div>;
  if(!entryPage&&(loading||guest||(!session&&error)))return <div className="app-shell entry-shell"><main id="main" className="entry-status" role="status">{error?<><h1>暂时无法读取登录状态</h1><p>账号资料仍保留，请重新连接。</p><button className="button button-primary" onClick={()=>void reload()}>重新读取</button><Link href="/account" className="text-link">前往登录</Link></>:<p>{guest?'正在前往登录…':'正在读取账号…'}</p>}</main></div>;
  return <div className={`app-shell${isCollapsed?' sidebar-collapsed':''}${open?' sidebar-open':''}${chatPage?' assistant-shell':''}`}>
    {mobile&&open&&<button type="button" className="app-sidebar-backdrop" aria-label="关闭导航遮罩" onClick={()=>setOpen(false)} tabIndex={-1}/>}
    <aside ref={sidebarRef} id="app-sidebar" className="app-sidebar" aria-label="导航菜单" role={mobile&&open?'dialog':undefined} aria-modal={mobile&&open?true:undefined} inert={mobile&&!open} onKeyDown={trap}>
      <div className="app-brand-row"><Link href="/" className="app-brand" aria-label="CampusPilot 我的方向首页" onClick={()=>setOpen(false)}><span className="app-brand-mark"><AppIcon name="compass"/></span><span className="app-brand-copy">CampusPilot<small>找到你的下一步</small></span></Link><button type="button" className="app-sidebar-close icon-button" aria-label="关闭导航菜单" onClick={()=>setOpen(false)}><AppIcon name="close"/></button></div>
      <div className="app-nav-section"><p className="app-nav-caption">你的校园机会</p><nav aria-label="主导航">{mainNavigation.map(item=><Link key={item.href} href={item.href} aria-label={item.label} title={item.label} aria-current={navigationActive(path,item.href)?'page':undefined} className={navigationActive(path,item.href)?'nav-active':''} onClick={()=>setOpen(false)}><AppIcon name={item.icon}/><span className="app-nav-copy">{item.label}</span></Link>)}</nav></div>
      <div className="app-nav-section app-tools"><p className="app-nav-caption">更多工具</p><nav aria-label="辅助导航">{toolNavigation.map(item=><Link key={item.href} href={item.href} aria-label={item.label} title={item.label} aria-current={navigationActive(path,item.href)?'page':undefined} className={navigationActive(path,item.href)?'nav-active':''} onClick={()=>setOpen(false)}><AppIcon name={item.icon}/><span className="app-nav-copy">{item.label}</span></Link>)}</nav></div>
      <Link href="/help" className="app-help-link" onClick={()=>setOpen(false)}>使用帮助 →</Link>
    </aside>
    <div className="app-workspace" inert={mobile&&open}>
      <header className="app-topbar"><div className="app-topbar-left"><button type="button" ref={toggleRef} className="icon-button sidebar-toggle" onClick={toggle} aria-label={toggleLabel} title={toggleLabel} aria-expanded={mobile?open:!isCollapsed} aria-controls="app-sidebar"><AppIcon name={mobile?'menu':'panel'}/></button><div className="app-breadcrumb"><span>我的空间</span><span aria-hidden="true">/</span><strong>{pageName(path)}</strong></div></div><AccountNav/></header>
      {children}
      <nav className="mobile-primary-nav" aria-label="手机主导航">{mainNavigation.filter(item=>['/','/discover','/saved','/assistant'].includes(item.href)).map(item=><Link key={item.href} href={item.href} aria-current={navigationActive(path,item.href)?'page':undefined}><AppIcon name={item.icon}/><span>{item.label}</span></Link>)}</nav>
      {session?.user&&path!=='/account'&&path!=='/help'&&<WelcomeGuide key={session.user.id} userId={session.user.id}/>}
      <footer className="app-footer"><span>CampusPilot · 校园机会</span><p>{session?.mode==='accounts'?'个人方向与收藏保存在账号下；参与条件与时效请以原公告为准。':'个人方向保存在本机；参与条件与时效请以原公告为准。'}</p></footer>
    </div>
  </div>;
}
