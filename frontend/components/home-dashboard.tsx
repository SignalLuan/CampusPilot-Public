'use client';
import Link from 'next/link';
import {useState} from 'react';
import {searchMatch} from '@/lib/search-match';
import {usePersonal} from './personal-match';
import {AppIcon} from './app-shell';
import {BatchedStudentArticles} from './batched-student-articles';
import {selectMatch,PROFILE_FIELDS} from '@/lib/profile-client';
import {type DiscoveryItem} from '@/lib/discovery';
import {assessStudentVisibility} from '@/lib/student-visibility';
import {PRIMARY_CATEGORIES} from '@/lib/domain';
import {defaultEvaluation,PRIORITY_WEIGHTS,groupDirectionItems,directionMode,selectDirectionMode,type DirectionMode,type EvaluationProfile} from '@/lib/direction-scoring';
import {DirectionPrioritySelect,DirectionWeightEditor} from './direction-rating';
import {mergeOwnedOpportunities,directionCandidates} from '@/lib/imported-opportunities';

export function HomeDashboard({items,problem,unavailable}:{items:DiscoveryItem[];problem:string|null;unavailable:boolean}){
  const {snapshot,loading,error,reload,persist}=usePersonal();
  const [category,setCategory]=useState(''),[keyword,setKeyword]=useState('');
  const [evaluationOverride,setEvaluationOverride]=useState<EvaluationProfile|null>(null),[sortingBusy,setSortingBusy]=useState(false),[sortingError,setSortingError]=useState(''),[sortingMessage,setSortingMessage]=useState('');
  const owned=snapshot?.imported_opportunities??[];
  const allItems=mergeOwnedOpportunities(items,owned);
  const profile=snapshot?.profile;
  const evaluation=evaluationOverride??profile?.evaluation??defaultEvaluation();
  const priority=evaluation.priority;
  const weights=evaluation.weights??PRIORITY_WEIGHTS[priority];
  async function saveEvaluation(value:EvaluationProfile){
    if(!profile)return;setEvaluationOverride(value);setSortingBusy(true);setSortingError('');setSortingMessage('');
    try{await persist({...profile,evaluation:value});setEvaluationOverride(null);setSortingMessage('评分偏好已保存。');}
    catch{setSortingError('当前评分与排序已预览，但偏好未保存到账号，请重试。');}finally{setSortingBusy(false);}
  }
  function changePriority(value:DirectionMode){
    const next=selectDirectionMode(evaluation,value);
    setEvaluationOverride(next);setSortingError('');setSortingMessage('');
    if(value!=='custom')void saveEvaluation(next);
  }
  const candidates=allItems.filter(item=>item.kind==='imported'||assessStudentVisibility({title:item.title}).visibility!=='archive');
  const related=directionCandidates(candidates,snapshot);
  const visible=related.filter(item=>(!category||item.primary_category===category)&&(searchMatch(keyword,`${item.title} ${item.publisher??''}`)>0));
  const grouped=snapshot?groupDirectionItems(visible,snapshot,priority,weights):{complete:[],pending:[]};
  const ratedItems=(group:DiscoveryItem[])=>group.map(item=>({...item,rating:snapshot?selectMatch(snapshot,`${item.kind}:${item.id}`,item.source_url)?.rating:undefined,ratingPriority:priority,ratingWeights:weights}));
  const filled=profile?PROFILE_FIELDS.filter(k=>k!=='avoid'&&profile[k].trim()).length:0;
  const tags=profile?[profile.interests,profile.focus,profile.needs].join('、').split(/[、,，;；\n]/).map(t=>t.trim()).filter(Boolean).slice(0,4):[];
  let empty;
  if(loading)empty=<div className="dashboard-empty" role="status">正在读取你的方向，查找相关机会…</div>;
  else if(error)empty=<div className="dashboard-empty" role="status"><h3>暂时无法读取你的方向</h3><p>公开公告与已保存的资料仍保留，请稍后重试。</p><button className="button button-secondary" onClick={()=>void reload()}>重新读取</button></div>;
  else if(!profile)empty=<div className="dashboard-empty"><h3>从你最想做的一件事开始</h3><p>写下目标、特长、兴趣或当前需求，后台会持续与你的方向对照新文章。</p><Link href="/profile" className="button button-primary">填写我的方向</Link></div>;
  else if(unavailable&&!owned.length)empty=<div className="dashboard-empty"><h3>公开列表暂时无法读取</h3><p>这次读取失败不代表没有机会，你的方向也没有被清空。</p><a href="/" className="button button-secondary">重新加载</a></div>;
  else if(!related.length)empty=<div className="dashboard-empty"><h3>暂未找到相关机会</h3><p>新文章到来后会继续对照。试试填写具体目标，例如“想参加编程比赛”，也可以主动搜索其他机会。</p><Link href="/discover" className="button button-secondary">去发现机会</Link></div>;
  else empty=<div className="dashboard-empty"><h3>没有符合当前筛选的推荐</h3><button className="button button-secondary" onClick={()=>{setKeyword('');setCategory('');}}>清除筛选</button></div>;
  return <main id="main" className="page-shell dashboard">
    <section className="dashboard-heading"><div><h1>我的方向</h1></div><Link href="/profile" className="button button-secondary"><AppIcon name="edit"/>编辑我的方向</Link></section>
    {problem&&<p className="collection-warning" role="status">{problem}</p>}
    <div className="dashboard-grid"><section className="dashboard-panel" aria-labelledby="recommendation-heading"><div className="dashboard-panel-header"><h2 id="recommendation-heading">与你的方向有关</h2><span>{loading?'读取中':error?'暂不可用':`${visible.length} 篇`}</span></div>
      {profile&&<><div className="dashboard-filters" aria-label="推荐类别筛选"><button type="button" aria-pressed={!category} onClick={()=>setCategory('')}>全部方向</button>{PRIMARY_CATEGORIES.filter(c=>related.some(i=>i.primary_category===c)).map(c=><button key={c} type="button" aria-pressed={category===c} onClick={()=>setCategory(c)}>{c}</button>)}</div><label className="dashboard-search"><AppIcon name="search"/><input type="search" aria-label="搜索推荐文章" value={keyword} onChange={e=>setKeyword(e.target.value)} placeholder="搜索标题或发布单位" maxLength={100}/></label></>}
      {snapshot?.error&&<p className="direction-notice" role="status">后台对照暂时失败，以下可能是上次结果。</p>}
      {profile&&profile.evaluation?.ai_consent!==true&&<p className="dashboard-score-note">当前为本地初评 · <Link className="text-link" href="/profile">评分设置</Link></p>}
      {visible.length&&!error?<>{grouped.complete.length>0&&<BatchedStudentArticles key={`complete:${category}:${keyword}:${priority}`} items={ratedItems(grouped.complete)} size={5} cycle searchQuery={keyword}/>}{grouped.pending.length>0&&<section aria-labelledby="direction-pending-heading"><h3 id="direction-pending-heading" className="direction-group-heading">待评分</h3><p className="direction-group-note">暂无可计算的评分，保留原文章顺序。</p><BatchedStudentArticles key={`pending:${category}:${keyword}`} items={ratedItems(grouped.pending)} size={5} cycle searchQuery={keyword}/></section>}</>:empty}
      {profile&&<details className="recommendation-settings"><summary>调整评分偏好</summary><div className="direction-sort"><label>排序偏好 <DirectionPrioritySelect value={directionMode(evaluation)} onChange={changePriority} disabled={sortingBusy||loading}/></label>{directionMode(evaluation)==='custom'&&<><DirectionWeightEditor weights={evaluation.weights!} disabled={sortingBusy||loading} onChange={weights=>{setEvaluationOverride({...evaluation,weights});setSortingError('');setSortingMessage('');}}/><div className="direction-weight-actions"><button type="button" className="button button-primary" disabled={sortingBusy||!evaluationOverride} onClick={()=>void saveEvaluation(evaluation)}>{sortingBusy?'正在保存…':'保存权重'}</button>{evaluationOverride&&<button type="button" className="button button-secondary" disabled={sortingBusy} onClick={()=>{setEvaluationOverride(null);setSortingError('');}}>取消调整</button>}<span role="status">{evaluationOverride?'已实时预览评分与排序，保存后记住设置。':'已使用保存的自定义权重。'}</span></div></>}<p className="secondary-text">按推荐评分降序，同分沿用文章顺序。调整权重即时更新评分与排序，不重新请求 AI。</p>{sortingMessage&&<p role="status">{sortingMessage}</p>}{sortingError&&<p role="alert">{sortingError}</p>}</div></details>}
      <div className="dashboard-panel-bottom"><span>{profile?'每次看少量，找到感兴趣的再展开。':'方向可以随时补充和修改'}</span><Link href="/discover" className="text-link">探索全部机会 →</Link></div>
    </section><aside className="dashboard-rail"><section className="dashboard-rail-card"><span className="eyebrow">MY DIRECTION</span><h2>{profile?'让机会更懂你的方向':'你想做些什么？'}</h2>{tags.length>0&&<div className="dashboard-tags">{tags.map((tag,i)=><span key={i}>{tag}</span>)}</div>}<p className="direction-snippet">{profile?.goals||profile?.ideas||'目标还在探索也没关系。写下现在最想做的一点。'}</p><Link className="button button-secondary" href="/profile"><AppIcon name="edit"/>{profile?'调整我的方向':'填写我的方向'}</Link></section><section className="dashboard-rail-card dashboard-rail-note"><AppIcon name="compass"/><h2>把注意力，留给值得参与的事</h2><p>教师内部活动、明确的回顾和已知过期内容放在全部公告中。参与对象或时效不明时，仍需在详情核对。</p><Link href="/discover?scope=all" className="text-link">查看全部公告 →</Link></section></aside></div>
    <p className="dashboard-footnote">推荐依据你的目标与兴趣寻找关联，具体报名条件和时效请按原公告核对。{snapshot?.last_scan&&<> 最近对照：{new Date(snapshot.last_scan).toLocaleString('zh-CN')}。</>}</p>
  </main>;
}
