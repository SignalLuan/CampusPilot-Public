import Link from 'next/link';
import {AssistantSelectButton} from './assistant-selection';
import {primaryCategoryLabel,filterQuery,type PrimaryCategory,type Filters} from '@/lib/domain';
import {DirectionRatingView} from './direction-rating';
import {basicRating,type DirectionRating,type DirectionPriority,type DirectionWeights} from '@/lib/direction-scoring';
export type StudentArticle={key:string;title:string;href:string;source_url?:string;publisher?:string|null;primary_category:PrimaryCategory;recommendationReason?:string;rating?:DirectionRating;ratingPriority?:DirectionPriority;ratingWeights?:DirectionWeights};
export function StudentArticles({items,filters}:{items:StudentArticle[];filters?:Filters}){
  const query=filters?filterQuery(filters):'';
  return <div className="student-article-list">{items.map(item=><article key={item.key} className="student-article"><h3><Link href={`${item.href}${query?(item.href.includes('?')?'&':'?')+query:''}`}>{item.title}</Link></h3><span className="student-category">{primaryCategoryLabel(item.primary_category)}{item.key.startsWith('imported:')?' · 我的导入':''}</span>{item.recommendationReason&&<p className="student-recommendation-reason">{item.recommendationReason}</p>}<DirectionRatingView rating={item.rating??basicRating(null,{title:item.title,category:item.primary_category})} compact priority={item.ratingPriority} weights={item.ratingWeights}/><AssistantSelectButton href={item.href} title={item.title} url={item.source_url}/></article>)}</div>;
}
