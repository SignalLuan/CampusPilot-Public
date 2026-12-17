'use client';
import {useEffect,useId,useRef,useState} from 'react';

export function ConfirmDialog({title,itemName,description,confirmLabel,onConfirm,onClose}:{title:string;itemName:string;description:string;confirmLabel:string;onConfirm:()=>Promise<void>;onClose:()=>void}){
  const dialog=useRef<HTMLDialogElement>(null),cancel=useRef<HTMLButtonElement>(null),pending=useRef(false),alive=useRef(true);
  const [busy,setBusy]=useState(false),[error,setError]=useState('');const id=useId();
  useEffect(()=>{
    alive.current=true;
    const previous=document.activeElement as HTMLElement|null;
    const restore=previous?.closest('details')?.querySelector('summary')??previous;
    dialog.current?.showModal();cancel.current?.focus();
    return()=>{alive.current=false;if(restore?.isConnected)restore.focus();};
  },[]);
  function close(){if(!pending.current)onClose();}
  async function confirm(){
    if(pending.current)return;pending.current=true;setBusy(true);setError('');
    try{await onConfirm();if(alive.current)onClose();}
    catch(e){if(alive.current)setError(e instanceof Error?e.message:'删除未完成，请稍后重试。');}
    finally{pending.current=false;if(alive.current)setBusy(false);}
  }
  return <dialog ref={dialog} className="confirm-dialog" aria-labelledby={id+'-title'} aria-describedby={id+'-description'} onCancel={e=>{e.preventDefault();close();}} onClick={e=>{if(e.target===e.currentTarget){const r=e.currentTarget.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)close();}}}>
    <div className="confirm-dialog-symbol" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 10v7M14 10v7"/></svg></div>
    <h2 id={id+'-title'}>{title}</h2><p className="confirm-dialog-object" title={itemName}>{itemName}</p><p id={id+'-description'}>{description}</p>
    {error&&<p className="account-inline-error" role="alert">{error}</p>}
    <div className="confirm-dialog-actions"><button ref={cancel} type="button" className="button button-secondary" disabled={busy} onClick={close}>取消</button><button type="button" className="button button-danger" disabled={busy} onClick={()=>void confirm()}>{busy?'正在删除…':confirmLabel}</button></div>
  </dialog>;
}
