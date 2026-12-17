"use client";
import Link from "next/link";
import {useAuth} from "./auth";
import {useFavorites} from "./favorites-provider";
import {kindOfFavoriteKey,noticeIdOfFavoriteKey,splitFavorites,type DiscoveryItem} from "@/lib/discovery";
import {useOptionalPersonal} from './personal-match';
import {mergeOwnedOpportunities,ownedArticleFavoriteKeys} from '@/lib/imported-opportunities';
import {DiscoveryCard} from "./discovery-card";

export function FavoriteButton({id,ids,sourceUrl}:{id?:string;ids?:string[];sourceUrl?:string}){
  const personal=useOptionalPersonal();
  const keys=ownedArticleFavoriteKeys(ids??(id?[id]:[]),sourceUrl,personal?.snapshot?.imported_opportunities??[]);
  const {state,toggle,busy}=useFavorites();
  const saved=state?keys.some(key=>state.ids.includes(key)):false;
  return <div className="favorite-control"><button type="button" className={`favorite-button${saved?" is-saved":""}`} disabled={!state||busy||!keys.length} aria-pressed={saved} onClick={()=>void toggle(keys)}><span aria-hidden="true">{saved?"★":"☆"}</span>{saved?"已收藏":"收藏"}</button>{state?.error&&<p role="alert" className="favorite-error">{state.error}</p>}</div>;
}
export function FavoritesList({items}:{items:DiscoveryItem[]}){
  const {session}=useAuth();
  const {state,toggle}=useFavorites();
  const personal=useOptionalPersonal();
  const merged=mergeOwnedOpportunities(items,personal?.snapshot?.imported_opportunities??[]);
  if(!state)return <p role="status">正在读取收藏…</p>;
  if(state.error)return <div className="state-panel" role="alert"><h2>暂时无法读取收藏</h2><p>{state.error}</p></div>;
  const {shown,missing}=splitFavorites(merged,state.ids);
  const total=shown.length+missing.length;
  return <>
    <div className="saved-summary"><strong>{total} 条收藏</strong><span>{session?.mode==='accounts'?'保存在你的账号下。':'保存在当前浏览器，清除网站数据会删除收藏。'}</span></div>
    {missing.length>0&&<section className="missing-favorites" aria-label="暂不可展示的收藏">
      <h2>{missing.length} 条收藏暂不在当前列表</h2>
      <p>收藏记录仍保留。列表窗口、来源读取或文章被移除都可能让卡片暂时取不到，这里不删除也不改写你的收藏。</p>
      <ul>{missing.map(key=><li className="missing-favorite" key={key}>
        <span>{kindOfFavoriteKey(key)==="collected"?"自动采集公告":kindOfFavoriteKey(key)==="imported"?"我的导入":"参考样本"} · {key}</span>
        <span className="missing-actions">{kindOfFavoriteKey(key)==='imported'&&<Link className="text-link" href={`/import?id=${key.slice(9)}`}>打开详情</Link>}{noticeIdOfFavoriteKey(key)&&<Link className="text-link" href={`/updates/${noticeIdOfFavoriteKey(key)}`}>打开详情</Link>}<button type="button" className="text-link" onClick={()=>void toggle([key])}>取消收藏</button></span>
      </li>)}</ul>
    </section>}
    {shown.length?<div className="opportunity-list">{shown.map(item=><DiscoveryCard key={item.key} item={item}/>)}</div>:<div className="state-panel"><h2>{total?"暂无可展示的收藏":"还没有收藏机会"}</h2><p>在公告列表中点击“收藏”，即可在这里继续查阅。</p><Link className="button button-primary" href="/discover">发现机会</Link></div>}
  </>;
}
