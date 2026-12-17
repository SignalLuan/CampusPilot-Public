'use client';
import Link from 'next/link';
import {createContext,useContext,useState,type ReactNode,type MouseEvent} from 'react';
import {usePathname} from 'next/navigation';
import {assistantHref,noticeFromHref,toggleNotice,type SelectedNotice} from '@/lib/assistant-selection';
import {useAuth,useOptionalAuth} from './auth';

type Selection={items:SelectedNotice[];toggle:(notice:SelectedNotice)=>void;clear:()=>void;error:string};
const Context=createContext<Selection|null>(null);
export function AssistantSelectionProvider({children}:{children:ReactNode}){
  const [items,setItems]=useState<SelectedNotice[]>([]),[error,setError]=useState('');
  function toggle(item:SelectedNotice){try{const next=toggleNotice(items,item);setItems(next);setError('');}catch{setError('一次最多选择5条通知。');}}
  return <Context.Provider value={{items,toggle,clear:()=>{setItems([]);setError('');},error}}>{children}<SelectionBar/></Context.Provider>;
}
function SelectionBar(){
  const selected=useContext(Context),path=usePathname(),{session}=useAuth();
  if(!selected||!session?.user||path==='/assistant'||!selected.items.length)return null;
  return <aside className="assistant-selection-bar" aria-label="已选对话通知"><span>已选 <strong>{selected.items.length}</strong> 条通知</span><Link className="button button-primary" href={assistantHref(selected.items)}>加入对话 →</Link><button type="button" className="text-link" onClick={selected.clear}>清空选择</button>{selected.error&&<span role="alert">{selected.error}</span>}</aside>;
}
export function AssistantSelectButton({href,title,url}:{href:string;title:string;url?:string}){
  const selected=useContext(Context),auth=useOptionalAuth(),session=auth?.session;
  if(!selected||!session?.user)return null;
  let item:SelectedNotice;try{item=noticeFromHref(href,title,url);}catch{return null;}
  const checked=selected.items.some(n=>n.key===item.key||Boolean(n.url&&n.url===item.url));
  function click(event:MouseEvent){event.preventDefault();event.stopPropagation();selected!.toggle(item);}
  return <div className="assistant-select"><button type="button" className={checked?'assistant-select-button is-selected':'assistant-select-button'} aria-pressed={checked} aria-label={`${checked?'取消选择':'选择通知'}：${title}`} onClick={click}><span aria-hidden="true">{checked?'✓':'+'}</span>{checked?'已加入讨论':'加入助理讨论'}</button>{selected.error&&<span className="assistant-inline-error" role="alert">{selected.error}</span>}</div>;
}
export function AskAssistantLink({href,title,url}:{href:string;title:string;url?:string}){
  let notice:SelectedNotice;try{notice=noticeFromHref(href,title,url);}catch{return null;}
  return <Link className="button button-secondary ask-assistant" href={assistantHref([notice])}>问问助理</Link>;
}
