'use client';
import Link from 'next/link';
import {expireSession,useAuth,useOptionalAuth} from './auth';
import {createContext,useCallback,useContext,useEffect,useRef,useState,type ReactNode} from 'react';
import {parseSnapshot,selectMatch,groupMatchReasons,type ArticleMatch,type DirectionProfile,type ProfileSnapshot} from '@/lib/profile-client';
import {DirectionRatingView} from './direction-rating';
import {basicRating,type EvaluationProfile} from '@/lib/direction-scoring';

type PersonalContext={snapshot:ProfileSnapshot|null;loading:boolean;error:string|null;reload:()=>Promise<void>;persist:(profile:DirectionProfile|null)=>Promise<ProfileSnapshot>};
const Context=createContext<PersonalContext|null>(null);
export function useOptionalPersonal(){return useContext(Context);}
export function usePersonal(){const context=useOptionalPersonal();if(!context)throw new Error('missing personal provider');return context;}
export function PersonalProvider({children}:{children:ReactNode}){
  const {session}=useAuth();
  const enabled=!!session&&(session.mode==='local'||!!session.user);
  const [snapshot,setSnapshot]=useState<ProfileSnapshot|null>(null),[loading,setLoading]=useState(true),[error,setError]=useState<string|null>(null);
  const epoch=useRef(0);
  const reload=useCallback(async()=>{
    const current=epoch.current;
    if(!enabled){setSnapshot(null);setLoading(false);setError(null);return;}
    try{
      const response=await fetch('/api/personal',{cache:'no-store'});if(response.status===401){if(current===epoch.current)setSnapshot(null);expireSession();throw new Error();}if(!response.ok)throw new Error();
      const result=parseSnapshot(await response.json());
      if(current===epoch.current){setSnapshot(result);setError(null);}
    }catch{if(current===epoch.current)setError('个人信息暂时无法读取，请稍后重试。');}
    finally{if(current===epoch.current)setLoading(false);}
  },[enabled]);
  useEffect(()=>{void reload();const timer=setInterval(()=>{void reload();},15000);return()=>{epoch.current++;clearInterval(timer);};},[reload]);
  const persist=useCallback(async(profile:DirectionProfile|null)=>{
    if(!enabled)throw new Error('请先登录。');
    const current=++epoch.current;
    const response=await fetch('/api/personal',{method:profile===null?'DELETE':'PUT',headers:{'Content-Type':'application/json'},...(profile===null?{}:{body:JSON.stringify(profile)}),cache:'no-store'});
    if(response.status===401){if(current===epoch.current)setSnapshot(null);expireSession();throw new Error('登录已失效，请重新登录。');}
    if(!response.ok)throw new Error('保存失败，填写内容仍保留在页面中，请稍后重试。');
    const result=parseSnapshot(await response.json());
    if(current===epoch.current){epoch.current++;setSnapshot(result);setError(null);setLoading(false);}return result;
  },[enabled]);
  return <Context.Provider value={{snapshot:enabled?snapshot:null,loading:enabled?loading:false,error:enabled?error:null,reload,persist}}>{children}</Context.Provider>;
}

export function MatchExplanation({match,compact=false}:{match:ArticleMatch;compact?:boolean}){
  const excluded=match.status==='excluded',related=match.status==='related';
  const entries=groupMatchReasons(excluded?match.excluded:match.reasons);
  return <div className={`personal-result result-${match.status}`}>
    <p className="personal-result-label">{related?'与你的方向有关':excluded?'命中你暂不关注的内容':'暂未发现明确关联'}</p>
    {entries.length>0 && (compact?<p>{entries.slice(0,2).map(r=>`${r.labels.join('、')}「${r.profile_excerpt}」`).join(' · ')}</p>:<ul className="match-reasons">{entries.map((r,i)=><li key={i}><p>{r.labels.join('、')}「{r.profile_excerpt}」{r.profile_excerpt===r.word?'与这篇文章相关':`对应文章中的「${r.word}」`}</p><blockquote>{r.excerpt}</blockquote><span>{r.location==='title'?'标题依据':'已保存正文依据'}</span></li>)}</ul>)}
    {!related&&!excluded&&!compact&&<p>当前规则未从文章中找到与你填写内容的明确关联。你仍可以自行查阅。</p>}
    {!compact&&<p className="secondary-text">关联理由帮助你发现机会；报名条件和时效仍需按原公告核对。</p>}
  </div>;
}

export function PersonalMatchContent({match,evaluation,compact=false}:{match:ArticleMatch|null|undefined;evaluation?:EvaluationProfile;compact?:boolean}){
  const rating=match?.rating;
  if(compact)return rating?<DirectionRatingView rating={rating} compact priority={evaluation?.priority} weights={evaluation?.weights}/>:<strong>暂未评分</strong>;
  return <>
    {rating?<DirectionRatingView rating={rating} priority={evaluation?.priority} weights={evaluation?.weights}/>:<p>暂未评分</p>}
    {match?<details className="personal-match-evidence"><summary>查看方向关联依据</summary><MatchExplanation match={match}/></details>:<p className="secondary-text">这篇文章正在等待后台匹配。</p>}
  </>;
}

export function PersonalMatch({articleKey,sourceUrl,title='',category,sourceText,compact=false}:{articleKey:string;sourceUrl:string;title?:string;category?:string;sourceText?:string;compact?:boolean}){
  const personal=useOptionalPersonal(),auth=useOptionalAuth();
  const session=auth?.session;
  const authorized=!!session&&(session.mode==='local'||!!session.user);
  const snapshot=authorized&&!personal?.loading&&!personal?.error?personal?.snapshot:null;
  const profile=snapshot?.profile??null;
  const match=snapshot&&profile?selectMatch(snapshot,articleKey,sourceUrl):undefined;
  // Public fallback deliberately uses the card title only, even when detail has sourceText.
  const stored=match?.status==='excluded'&&match.rating?.method==='ai'?undefined:match?.rating;
  const rating=basicRating(profile,{title,category},stored);
  const ratingView=<DirectionRatingView rating={rating} priority={profile?.evaluation?.priority} weights={profile?.evaluation?.weights} compact={compact}/>;
  if(!profile)return <section className={compact?'personal-card-match':'personal-detail-note'} aria-label="公告类型初评">{ratingView}{!compact&&<><p className="secondary-text">通用类型初评，尚未结合个人方向。</p>{personal?.error?<p className="secondary-text">个人匹配暂时无法读取。<Link href="/profile" className="text-link">前往我的方向重试</Link></p>:<Link className="text-link" href={session?.mode==='accounts'&&!session.user?'/account':'/profile'}>{session?.mode==='accounts'&&!session.user?'登录后填写我的方向 →':'填写我的方向 →'}</Link>}</>}</section>;
  return <section className={compact?'personal-card-match':'personal-detail-note'} aria-label="个人方向匹配">
    {ratingView}
    {!compact&&match&&<details className="personal-match-evidence"><summary>查看方向关联依据</summary><MatchExplanation match={match}/></details>}
    {!compact&&snapshot?.error&&<details className="personal-match-evidence"><summary>后台状态</summary><p className="secondary-text">后台扫描暂时失败，下面可能是上次结果。</p></details>}
    {!compact&&<Link className="text-link" href="/profile">查看或修改我的方向 →</Link>}
  </section>;
}
