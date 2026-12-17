import Link from "next/link";
import {getApi} from "@/lib/api";
import {ApiError} from "@/lib/api-core";
import {formatDate,primaryCategoryLabel} from "@/lib/domain";
import type {CollectedDetail} from "@/lib/types";
import {SourceLink,ErrorPanel} from "@/components/ui";
import {ReportReader} from "@/components/report-reader";
import {LiveUpdates} from "@/components/live-updates";
import {FavoriteButton} from "@/components/favorites";
import {collectedDetailFavoriteKeys} from "@/lib/detail-favorites";
import type {ListResponse} from "@/lib/types";
import {PersonalMatch} from "@/components/personal-match";
import {collectedReadingState} from "@/lib/updates";
import {AskAssistantLink} from '@/components/assistant-selection';

export const dynamic="force-dynamic";
export default async function CollectedPage({params}:{params:Promise<{id:string}>}){
  const {id}=await params;let item:CollectedDetail|null=null,missing=false;
  const [detailResult,samplesResult]=await Promise.allSettled([getApi().collected(id),getApi().list({q:"",category:""})]);
  if(detailResult.status==='rejected')missing=detailResult.reason instanceof ApiError&&detailResult.reason.code==='not_found';
  else item=detailResult.value;
  const samples:ListResponse|null=samplesResult.status==='fulfilled'?samplesResult.value:null;
  const favoriteKeys=item?collectedDetailFavoriteKeys(item,samples):[];
  const reading=item?collectedReadingState(item):null;
  return <main id="main" className="page-shell updates-page"><div className="detail-toolbar"><Link className="button button-secondary back-to-list" href="/">← 返回我的方向</Link>{item&&<SourceLink className="button button-primary" url={item.url}/>}</div>
    {!item?missing?<div className="state-panel"><h1>未找到这条记录</h1></div>:<ErrorPanel retryHref={`/updates/${id}`}/>:<>
      <p className="secondary-text"><span className="category-label">{primaryCategoryLabel(item.primary_category)}</span> · {new URL(item.url).hostname==='mp.weixin.qq.com'?'公众号文章':'官网文章'} · {item.publisher} · 发布日期 {formatDate(item.published_date)}</p>
      <div className="detail-favorite"><FavoriteButton ids={favoriteKeys} sourceUrl={item.url}/><AskAssistantLink href={`/updates/${id}`} title={item.title} url={item.url}/></div>
      <PersonalMatch articleKey={`collected:${id}`} sourceUrl={item.url} title={item.title} category={item.primary_category}/>
      {item.report?<ReportReader initial={item.report}/>:<section className="detail-section"><h1>{item.title}</h1><p role="status">{reading?.message}</p>{reading?.poll&&<LiveUpdates enabled/>}</section>}
      {(!item.report||item.report.body.status!=='read')&&<details className="source-disclosure" open={!item.report&&reading?.revealSource}><summary>{item.body_text_available===false?"已保存的读取范围与资源":"已保存的网页正文"}</summary><pre className="collected-source">{item.source_text}</pre></details>}
    </>}
  </main>;
}
