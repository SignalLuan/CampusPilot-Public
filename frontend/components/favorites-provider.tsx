'use client';
import {createContext,useCallback,useContext,useEffect,useRef,useState,type ReactNode} from 'react';
import {readFavorites,toggleArticleFavorite,type FavoriteResult} from '@/lib/favorites';
import {parseFavoriteIds} from '@/lib/auth-client';
import {expireSession,useAuth} from './auth';
type FavoritesContext={state:FavoriteResult|null;busy:boolean;toggle:(keys:string[])=>Promise<void>};
const Context=createContext<FavoritesContext|null>(null);
export function useFavorites(){const context=useContext(Context);if(!context)throw new Error('missing favorites provider');return context;}
export function FavoritesProvider({children}:{children:ReactNode}){
  const {session}=useAuth();const [state,setState]=useState<FavoriteResult|null>(null),[busy,setBusy]=useState(false);
  const epoch=useRef(0),writing=useRef(false);
  const refresh=useCallback(async()=>{
    const current=++epoch.current;
    if(!session){setState(null);return;}
    if(session.mode==='accounts'&&!session.user){setState({ids:[],error:'登录后即可读取和保存收藏。'});return;}
    if(session.mode==='local'){
      try{setState(readFavorites(window.localStorage));}catch{setState({ids:[],error:'浏览器存储不可用，暂时无法读取或保存收藏。'});}return;
    }
    try{const response=await fetch('/api/favorites',{cache:'no-store'});if(response.status===401){if(current===epoch.current)setState(null);expireSession();return;}if(!response.ok)throw new Error();const ids=parseFavoriteIds(await response.json());if(current===epoch.current)setState({ids,error:null});}
    catch{if(current===epoch.current)setState({ids:[],error:'收藏暂时无法读取，请稍后重试。'});}
  },[session]);
  useEffect(()=>{
    const storage=(event:StorageEvent)=>{if(event.key==='campuspilot.favorites.v1'||event.key==='campuspilot.favorites.changed')void refresh();};
    const update=()=>void refresh();
    void refresh();window.addEventListener('storage',storage);window.addEventListener('focus',update);
    return()=>{epoch.current++;window.removeEventListener('storage',storage);window.removeEventListener('focus',update);};
  },[refresh]);
  const toggle=useCallback(async(keys:string[])=>{
    if(writing.current||!session)return;
    if(session.mode==='local'){
      try{const result=toggleArticleFavorite(window.localStorage,keys);setState(result);}catch{setState(old=>({ids:old?.ids??[],error:'收藏未保存，请检查浏览器存储权限后重试。'}));}return;
    }
    if(!session.user){setState({ids:[],error:'登录后即可保存收藏。'});return;}
    writing.current=true;setBusy(true);const current=++epoch.current;
    try{const response=await fetch('/api/favorites',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({keys}),cache:'no-store'});
      if(response.status===401){if(current===epoch.current)setState(null);expireSession();return;}if(!response.ok)throw new Error();const ids=parseFavoriteIds(await response.json());if(current===epoch.current)setState({ids,error:null});
      try{localStorage.setItem('campuspilot.favorites.changed',String(Date.now())+Math.random());}catch{/* Optional cross-tab refresh; no favorites are stored here. */}
    }catch{if(current===epoch.current)setState(old=>({ids:old?.ids??[],error:'收藏未保存，请稍后重试。'}));}
    finally{writing.current=false;setBusy(false);}
  },[session]);
  return <Context.Provider value={{state,busy,toggle}}>{children}</Context.Provider>;
}
