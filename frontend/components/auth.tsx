'use client';
import Link from 'next/link';
import {createContext,useCallback,useContext,useEffect,useRef,useState,type FormEvent,type ReactNode} from 'react';
import {AUTH_CHANGE_KEY,parseSession,sessionIdentity,type AuthSession} from '@/lib/auth-client';
import {AccountProfile} from './account-profile';
import {UserAvatar} from './user-avatar';
import {safeReturnPath} from '@/lib/user-journey';
type AuthContext={session:AuthSession|null;loading:boolean;error:string|null;reload:()=>Promise<void>;invalidate:()=>void;changed:()=>void};
const Context=createContext<AuthContext|null>(null);
export function useOptionalAuth(){return useContext(Context);}
export function useAuth(){const context=useOptionalAuth();if(!context)throw new Error('missing auth provider');return context;}
export function expireSession(){window.dispatchEvent(new Event('campuspilot-session-expired'));}
export function AuthProvider({children}:{children:ReactNode}){
  const [session,setSession]=useState<AuthSession|null>(null),[loading,setLoading]=useState(true),[error,setError]=useState<string|null>(null);
  const epoch=useRef(0),channel=useRef<BroadcastChannel|null>(null);
  const invalidate=useCallback(()=>{epoch.current++;setSession(null);setLoading(true);},[]);
  const reload=useCallback(async()=>{
    const current=++epoch.current;
    try{const response=await fetch('/api/auth/session',{cache:'no-store',credentials:'same-origin',signal:AbortSignal.timeout(10000)});if(!response.ok)throw new Error();const result=parseSession(await response.json());if(current===epoch.current){setSession(previous=>sessionIdentity(previous)===sessionIdentity(result)&&previous?.user?.role===result.user?.role&&previous?.user?.username===result.user?.username&&previous?.user?.nickname===result.user?.nickname&&previous?.user?.avatar_version===result.user?.avatar_version?previous:result);setError(null);}}
    catch{if(current===epoch.current){setSession(null);setError('登录状态暂时无法读取，请稍后重试。');}}
    finally{if(current===epoch.current)setLoading(false);}
  },[]);
  const changed=useCallback(()=>{invalidate();channel.current?.postMessage('changed');try{localStorage.setItem(AUTH_CHANGE_KEY,String(Date.now())+Math.random());}catch{/* Optional notification only. */}},[invalidate]);
  useEffect(()=>{
    const refresh=()=>{invalidate();void reload();};
    const storage=(event:StorageEvent)=>{if(event.key===AUTH_CHANGE_KEY)refresh();};
    const visible=()=>{if(document.visibilityState==='visible')void reload();};
    const expired=()=>{changed();void reload();};
    if(typeof BroadcastChannel!=='undefined'){channel.current=new BroadcastChannel(AUTH_CHANGE_KEY);channel.current.onmessage=refresh;}
    window.addEventListener('storage',storage);window.addEventListener('focus',visible);window.addEventListener('pageshow',refresh);document.addEventListener('visibilitychange',visible);window.addEventListener('campuspilot-session-expired',expired);
    void reload();const timer=setInterval(()=>void reload(),15000);
    return()=>{epoch.current++;clearInterval(timer);channel.current?.close();channel.current=null;window.removeEventListener('storage',storage);window.removeEventListener('focus',visible);window.removeEventListener('pageshow',refresh);document.removeEventListener('visibilitychange',visible);window.removeEventListener('campuspilot-session-expired',expired);};
  },[reload,invalidate,changed]);
  return <Context.Provider value={{session,loading,error,reload,invalidate,changed}}>{children}</Context.Provider>;
}
export function AccountNav(){
  const {session,changed}=useAuth();const [busy,setBusy]=useState(false),[error,setError]=useState('');
  async function logout(){setBusy(true);setError('');try{const response=await fetch('/api/auth/session',{method:'DELETE',cache:'no-store'});if(!response.ok&&response.status!==401)throw new Error();changed();window.location.replace('/account');}catch{setError('退出未完成，请重试。');setBusy(false);}}
  if(session?.mode==='local')return <Link href="/profile" className="app-account" aria-label="编辑我的方向"><svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="m16 8-2.5 5.5L8 16l2.5-5.5L16 8Z"/></svg><span>我的方向</span></Link>;
  return <div className="account-nav">{session?.user?<><Link href="/account" className="app-account app-account-profile" aria-label={'账号设置：'+(session.user.nickname??session.user.username)} title="编辑头像和昵称"><UserAvatar key={session.user.id} user={session.user}/><span className="account-display-name">{session.user.nickname??session.user.username}</span></Link><button type="button" className="text-link" disabled={busy} onClick={()=>void logout()}>{busy?'正在退出…':'退出'}</button></>:<Link href="/account" className="app-account">登录 / 注册</Link>}{error&&<span role="alert">{error}</span>}</div>;
}
export function AccountPage(){
  const {session,loading,error,reload,changed}=useAuth();const [register,setRegister]=useState(false),[busy,setBusy]=useState(false),[message,setMessage]=useState('');
  async function submit(event:FormEvent<HTMLFormElement>){
    event.preventDefault();setBusy(true);setMessage('');const form=new FormData(event.currentTarget);
    const body={username:String(form.get('username')??''),password:String(form.get('password')??'')};
    try{const response=await fetch('/api/auth/'+(register?'register':'session'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),cache:'no-store'});
      if(!response.ok){setMessage(response.status===429?'尝试过于频繁，请稍后重试。':register?'注册未完成，请检查用户名和密码，或尝试其他用户名。':'登录未完成，请检查用户名和密码。');return;}
      const result=parseSession(await response.json());if(!result.user)throw new Error();changed();window.location.replace(safeReturnPath(new URLSearchParams(window.location.search).get('next')));
    }catch{setMessage('暂时无法连接，请稍后重试。');}finally{setBusy(false);}
  }
  return <main id="main" className={'page-shell direction-page'+(!session?.user?' account-entry-page':'')}><section className="direction-hero"><div><h1>{session?.user?'我的账号':register?'创建账号':'登录 CampusPilot'}</h1></div></section>
    {!session?.user&&<div className="account-introduction"><p>找到适合你的校园机会。</p><div><span>按兴趣看推荐</span><span>搜索活动与比赛</span><span>让助理帮你做计划</span></div></div>}
    {error&&<p role="alert" className="direction-notice">{error} <button className="text-link" onClick={()=>void reload()}>重新读取</button></p>}
    {loading?<p role="status">正在读取登录状态…</p>:session?.mode==='local'?<p>当前为本机模式，可直接<Link className="text-link" href="/profile">编辑我的方向</Link>。</p>:session?.user?<AccountProfile key={session.user.id} user={session.user}/>:<form className="account-form direction-form" onSubmit={submit}><fieldset disabled={busy||!session}><legend>{register?'使用用户名和密码注册':'使用账号登录'}</legend>
      <div className="direction-field"><label htmlFor="account-username">用户名</label><input id="account-username" name="username" autoComplete="username" maxLength={128} required/></div>
      <div className="direction-field"><label htmlFor="account-password">密码</label><input id="account-password" name="password" type="password" autoComplete={register?'new-password':'current-password'} minLength={register?6:1} maxLength={128} required/>{register&&<p>至少 6 个字符。</p>}</div>
      <div className="direction-form-actions"><button className="button button-primary" type="submit">{busy?'正在处理…':register?'注册并登录':'登录'}</button><button className="text-link" type="button" onClick={()=>{setRegister(v=>!v);setMessage('');}}>{register?'已有账号，去登录':'没有账号，去注册'}</button></div></fieldset>{message&&<p role="alert" className="direction-notice">{message}</p>}<p className="account-device-note">换设备也用原账号登录，无需重新注册。</p></form>}
  </main>;
}
