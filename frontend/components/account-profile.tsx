'use client';
import Link from 'next/link';
import {useEffect,useRef,useState,type FormEvent} from 'react';
import {parseSession,type AuthUser} from '@/lib/auth-client';
import {useAuth,expireSession} from './auth';
import {UserAvatar} from './user-avatar';

async function readAvatar(file:File):Promise<string>{
  if(!['image/png','image/jpeg','image/webp'].includes(file.type))throw new Error('请选择 JPG、PNG 或 WebP 图片。');
  if(file.size>4*1024*1024)throw new Error('图片不能超过 4 MiB，请换一张较小的图片。');
  const bitmap=await createImageBitmap(file);
  try{
    if(bitmap.width*bitmap.height>24000000)throw new Error('图片尺寸过大，请选择 2400 万像素以内的图片。');
    const canvas=document.createElement('canvas');canvas.width=256;canvas.height=256;
    const context=canvas.getContext('2d');if(!context)throw new Error('暂时无法读取图片，请更换图片后重试。');
    const side=Math.min(bitmap.width,bitmap.height);context.fillStyle='#fff';context.fillRect(0,0,256,256);
    context.drawImage(bitmap,(bitmap.width-side)/2,(bitmap.height-side)/2,side,side,0,0,256,256);
    return canvas.toDataURL('image/png');
  }finally{bitmap.close();}
}

export function AccountProfile({user}:{user:AuthUser}){
  const {reload}=useAuth();
  const [nickname,setNickname]=useState(user.nickname??user.username),[avatar,setAvatar]=useState<string|null|undefined>(undefined);
  const [saved,setSaved]=useState(user),[busy,setBusy]=useState(false),[reading,setReading]=useState(false),[error,setError]=useState(''),[message,setMessage]=useState('');
  const input=useRef<HTMLInputElement>(null),alive=useRef(true),readTicket=useRef(0),saving=useRef(false);
  useEffect(()=>{alive.current=true;return()=>{alive.current=false;readTicket.current++;};},[]);
  const changed=nickname!==(saved.nickname??saved.username)||avatar!==undefined;
  useEffect(()=>{if(!changed&&!busy&&!reading){setSaved(user);setNickname(user.nickname??user.username);}},[user,changed,busy,reading]);
  const validName=!!nickname.trim()&&[...nickname.trim()].length<=24&&!/[\x00-\x1f\x7f]/.test(nickname);
  async function choose(file:File){
    const ticket=++readTicket.current;setReading(true);setError('');setMessage('');
    try{const value=await readAvatar(file);if(alive.current&&ticket===readTicket.current)setAvatar(value);}
    catch(e){if(alive.current&&ticket===readTicket.current)setError(e instanceof Error?e.message:'图片读取失败，请换一张图片。');}
    finally{if(alive.current&&ticket===readTicket.current)setReading(false);}
  }
  async function save(event:FormEvent){
    event.preventDefault();if(saving.current||reading||!changed||!validName)return;
    saving.current=true;setBusy(true);setError('');setMessage('');
    try{
      const response=await fetch('/api/auth/profile',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({nickname:nickname.trim(),...(avatar===undefined?{}:{avatar})}),cache:'no-store',signal:AbortSignal.timeout(15000)});
      if(response.status===401){expireSession();throw new Error('登录已过期，请重新登录后保存。');}
      if(!response.ok)throw new Error(response.status===413?'图片过大，请换一张图片。':response.status===422?'昵称或图片未通过检查，请修改后重试。':'保存未完成，请稍后重试；你的修改仍保留在这里。');
      const result=parseSession(await response.json());
      if(!result.user||result.user.id!==user.id)throw new Error('账号状态已变化，请刷新后重试。');
      if(!alive.current)return;
      setSaved(result.user);setNickname(result.user.nickname??result.user.username);setAvatar(undefined);setMessage('个人资料已保存。');await reload();
    }catch(e){if(alive.current)setError(e instanceof Error?e.message:'连接中断，修改仍保留，请重试保存。');}
    finally{saving.current=false;if(alive.current)setBusy(false);}
  }
  return <form className="account-profile-card" onSubmit={save} aria-labelledby="account-profile-title">
    <header><span className="eyebrow">PERSONAL DETAILS</span><h2 id="account-profile-title">让这里更像你的空间</h2><p>设置头像和昵称，登录用户名保持不变。</p></header>
    <fieldset disabled={busy||reading}>
      <legend className="sr-only">编辑头像和昵称</legend>
      <div className="account-avatar-editor"><UserAvatar user={saved} preview={avatar} large/><div><label className="account-field-label">我的头像</label><div className="account-avatar-buttons"><button type="button" className="button button-secondary" onClick={()=>input.current?.click()}>更换头像</button>{(avatar!==null&&(avatar!==undefined||saved.avatar_version))&&<button type="button" className="text-link" onClick={()=>{readTicket.current++;setAvatar(null);setMessage('');setError('');}}>恢复默认头像</button>}</div><p id="avatar-help">JPG、PNG 或 WebP，最大 4 MiB；自动居中裁剪。</p></div></div>
      <input ref={input} type="file" className="sr-only" aria-label="选择头像图片" accept="image/jpeg,image/png,image/webp" tabIndex={-1} aria-describedby="avatar-help" onChange={e=>{const file=e.currentTarget.files?.[0];e.currentTarget.value='';if(file)void choose(file);}}/>
      <div className="account-name-field"><label className="account-field-label" htmlFor="account-nickname">昵称</label><input id="account-nickname" value={nickname} onChange={e=>{setNickname(e.target.value);setMessage('');}} aria-describedby="nickname-help" aria-invalid={!validName} autoComplete="nickname" required/><div className="account-field-hint"><span id="nickname-help">1–24 个字符，可使用中文和表情。</span><span>{[...nickname.trim()].length}/24</span></div></div>
      <div className="account-login-name"><span>登录用户名</span><strong>{user.username}</strong><small>用于登录，修改昵称不会影响账号。</small></div>
      <div className="account-profile-actions"><button type="submit" className="button button-primary" disabled={!changed||!validName||busy||reading}>{busy?'正在保存…':reading?'正在读取图片…':'保存资料'}</button>{changed&&<button type="button" className="text-link" onClick={()=>{setNickname(saved.nickname??saved.username);setAvatar(undefined);setError('');setMessage('');}}>放弃修改</button>}</div>
    </fieldset>
    {reading&&<p className="account-inline-message" role="status">正在准备头像预览…</p>}
    {error&&<p className="account-inline-error" role="alert">{error}</p>}
    {message&&<p className="account-inline-success" role="status">✓ {message}</p>}
    <footer>资料仅用于你的账号展示。<Link className="text-link" href="/profile">编辑我的方向 →</Link></footer>
  </form>;
}
