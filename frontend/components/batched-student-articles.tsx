'use client';
import {useRef,useState} from 'react';
import {articleBatch} from '@/lib/article-batches';
import type {Filters} from '@/lib/domain';
import {selectMatch,type ProfileSnapshot} from '@/lib/profile-client';
import {useOptionalPersonal} from './personal-match';
import {StudentArticles,type StudentArticle} from './student-articles';
import {basicRating,recommendationScore,type DirectionRating} from '@/lib/direction-scoring';
import {searchMatch} from '@/lib/search-match';

export function withPersonalRatings<T extends StudentArticle>(items:T[],snapshot:ProfileSnapshot|null|undefined,query=''):(T&{rating:DirectionRating})[]{
  const evaluation=snapshot?.profile?.evaluation;
  return items.map(item=>{
    const match=snapshot?.profile?(item.source_url?selectMatch(snapshot,item.key,item.source_url):snapshot.matches.find(m=>m.key===item.key)):undefined;
    // Any excluded alias takes precedence over a score previously injected by a caller.
    const stored=match?.status==='excluded'?(match.rating?.method==='ai'?undefined:match.rating):match?.rating??item.rating;
    const reason=match?.status==='related'?match.reasons.slice(0,2).map(reason=>`${reason.label}「${reason.profile_excerpt}」与文章中的「${reason.word}」相关`).join('；'):item.key.startsWith('imported:')?'你主动导入的公告':undefined;
    return {...item,recommendationReason:reason,rating:basicRating(snapshot?.profile??null,{title:item.title,category:item.primary_category},stored),ratingPriority:item.ratingPriority??evaluation?.priority,ratingWeights:item.ratingWeights??evaluation?.weights};
  }).sort((a,b)=>(recommendationScore(b.rating,b.ratingPriority,b.ratingWeights)??0)-(recommendationScore(a.rating,a.ratingPriority,a.ratingWeights)??0))
    .sort((a,b)=>query.trim()?searchMatch(query,b.title+' '+(b.publisher??''))-searchMatch(query,a.title+' '+(a.publisher??'')):0);
}

export function BatchedStudentArticles({items,filters,size=5,cycle=false,searchQuery}:{items:StudentArticle[];filters?:Filters;size?:number;cycle?:boolean;searchQuery?:string}){
  const personal=useOptionalPersonal();
  const [requestedPage,setPage]=useState(0),listRef=useRef<HTMLDivElement>(null);
  const ranked=withPersonalRatings(items,personal?.snapshot,searchQuery??filters?.q??'');
  const batch=articleBatch(ranked,requestedPage,size);
  function change(page:number){
    setPage(page);
    requestAnimationFrame(()=>{
      listRef.current?.focus({preventScroll:true});
      listRef.current?.scrollIntoView({block:'start',behavior:window.matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
    });
  }
  return <><div className="article-batch-content" ref={listRef} tabIndex={-1} role="region" aria-label={cycle?'本组推荐':'本页机会'}><StudentArticles items={batch.items} filters={filters}/></div>
    {batch.pageCount>1&&<nav className="article-batch-controls" aria-label={cycle?'推荐分组':'公告分页'}>
      <span aria-live="polite" aria-atomic="true">{batch.start}–{batch.end} / {batch.total} 条</span>
      <div><button type="button" className="button button-secondary" disabled={batch.page===0} onClick={()=>change(batch.page-1)}>{cycle?'上一组':'上一页'}</button><button type="button" className="button button-primary" disabled={!cycle&&batch.page===batch.pageCount-1} onClick={()=>change((batch.page+1)%batch.pageCount)}>{cycle?'换一组':'下一页'}</button></div>
    </nav>}
  </>;
}
