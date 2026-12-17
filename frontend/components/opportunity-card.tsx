import Link from "next/link";
import { categoryLabel, detailHref, formatDate, sourceHost, type Filters } from "@/lib/domain";
import { noticeOverview } from "@/lib/notice-presentation";
import type { Opportunity } from "@/lib/types";
import { SourceLink, StatusBadge } from "./ui";
import { FavoriteButton } from "./favorites";

export function OpportunityCard({item, filters}: {item:Opportunity; filters:Filters}) {
  const href = detailHref(item.id, filters);
  const overview = noticeOverview(item);
  return <article className="opportunity-card">
    <div className="card-topline"><span className="category-label">{categoryLabel(item.category)}</span><StatusBadge status={item.temporal_status}/></div>
    <h3><Link className="card-entry-link" href={href}>{item.title}</Link></h3>
    <p className="card-publisher">{item.publisher ?? "发布单位未注明"}</p>
    <FavoriteButton id={item.id}/>
    <dl className="card-facts"><div className="deadline-fact"><dt>申请截止</dt><dd>{overview.deadline}</dd></div><div><dt>活动安排</dt><dd>{overview.schedule}</dd></div><div><dt>活动地点</dt><dd>{overview.location}</dd></div>{item.content_summary?.capacity && <div className="card-capacity"><dt>招募名额</dt><dd>{overview.capacity}</dd></div>}</dl>
    <div className="card-bottom"><div className="card-source"><span>{sourceHost(item.source_url) ?? "来源待核验"}</span><span>发布于 {formatDate(item.published_date)}</span></div><div className="card-actions"><SourceLink className="text-link card-original-link" url={item.source_url}>查看原文</SourceLink><span className="card-detail-link" aria-hidden="true">查看详情 →</span></div></div>
  </article>;
}
