'use client';
import {useEffect,useId,useRef,type ReactNode} from 'react';

export function AssistantPanel({title,className='',open=true,onClose,children}:{title:string;className?:string;open?:boolean;onClose:()=>void;children:ReactNode}){
  const dialog=useRef<HTMLDialogElement>(null),close=useRef<HTMLButtonElement>(null),id=useId();
  useEffect(()=>{
    if(!open)return;
    const previous=document.activeElement as HTMLElement|null;
    const element=dialog.current;element?.showModal();close.current?.focus();
    return()=>{element?.close();if(previous?.isConnected)previous.focus();};
  },[open]);
  return <dialog ref={dialog} className={'assistant-panel '+className} aria-labelledby={id} onCancel={e=>{e.preventDefault();onClose();}} onClick={e=>{if(e.target!==e.currentTarget)return;const r=e.currentTarget.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)onClose();}}>
    <header className="assistant-panel-heading"><h2 id={id}>{title}</h2><button ref={close} type="button" className="assistant-panel-close" aria-label={'关闭'+title} onClick={onClose}>×</button></header>
    <div className="assistant-panel-body">{children}</div>
    <footer className="assistant-panel-footer"><button type="button" className="button button-primary" onClick={onClose}>返回对话输入</button></footer>
  </dialog>;
}
