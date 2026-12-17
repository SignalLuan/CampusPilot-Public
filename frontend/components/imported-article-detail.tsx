'use client';
import Link from 'next/link';
import {ActivityReport} from './activity-report';
import {FavoriteButton} from './favorites';
import {AskAssistantLink} from './assistant-selection';
import {PersonalMatch,useOptionalPersonal} from './personal-match';
import {SourceLink} from './ui';
import {activityPresentation,type ImportReport} from '@/lib/import-report';
import {formatDate,primaryCategoryLabel} from '@/lib/domain';
import {favoriteKeysFor,type KeySource} from '@/lib/detail-favorites';

export function ImportedArticleDetail({report,onRegenerate,regenerating=false,favoriteSources=[]}:{report:ImportReport;onRegenerate?:()=>void;regenerating?:boolean;favoriteSources?:KeySource[]}){
  const personal=useOptionalPersonal();
  const card=personal?.snapshot?.imported_opportunities?.find(item=>item.id===report.id||item.source_url===report.source_url);
  if(report.origin==='automatic')return <ActivityReport report={report} onRegenerate={onRegenerate} regenerating={regenerating}/>;
  const title=activityPresentation(report).title,href=`/import?id=${report.id}`;
  return <div className="imported-article-detail">
    <div className="detail-toolbar"><Link className="button button-secondary back-to-list" href="/import">← 返回导入公告</Link><SourceLink className="button button-primary" url={report.source_url}/></div>
    <p className="secondary-text"><span className="category-label">{primaryCategoryLabel(card?.primary_category??'unknown')}</span> · 我的导入 · 仅本人可见 · {report.body.author??'发布单位未注明'} · 发布日期 {formatDate(report.body.published_at)}</p>
    <div className="detail-favorite"><FavoriteButton sourceUrl={report.source_url} ids={favoriteKeysFor({kind:'imported',id:report.id,url:report.source_url},favoriteSources)}/><AskAssistantLink href={href} title={title} url={report.source_url}/></div>
    <PersonalMatch articleKey={`imported:${report.id}`} sourceUrl={report.source_url} title={title} category={card?.primary_category}/>
    <ActivityReport report={report} onRegenerate={onRegenerate} regenerating={regenerating}/>
  </div>;
}
