import Link from "next/link";
import { formatDate, primaryCategoryLabel } from "@/lib/domain";
import { fieldDisplay, publishedDateLabel, sourceLabel, type DiscoveryItem } from "@/lib/discovery";
import { SourceLink } from "./ui";
import { FavoriteButton } from "./favorites";
import {PersonalMatch} from "./personal-match";
import {AssistantSelectButton} from './assistant-selection';

/**
 * One card for both sources. The source tag and the processing tag stay separate so a
 * collected article can never read as a reviewed reference sample, and a field that is
 * merely unknown says so instead of claiming the source never provided it.
 */
export function DiscoveryCard({item}: {item:DiscoveryItem}) {
  const fields = fieldDisplay(item);
  const published = item.published_date !== null && publishedDateLabel(item.published_date) !== "发布日期未知";
  return <article className={`opportunity-card discovery-card is-${item.kind}`}>
    <div className="card-topline">
      <span className="category-label">{primaryCategoryLabel(item.primary_category)}</span>
      <span className={`kind-tag kind-${item.kind}`}>{item.kind === "reference" ? "参考样本" : item.kind==='imported'?'我的导入':'自动采集'}</span>
      <span className={`tone-tag tone-${item.tone}`}>{item.status_label}</span>
    </div>
    <h3><Link className="card-entry-link" href={item.href}>{item.title}</Link></h3>
    <p className="card-publisher">{item.publisher ?? "发布单位未注明"}</p>
    {item.favorite_keys.length>0&&<FavoriteButton ids={item.favorite_keys} sourceUrl={item.source_url}/>}
    <AssistantSelectButton href={item.href} title={item.title} url={item.source_url}/>
    <PersonalMatch articleKey={`${item.kind}:${item.id}`} sourceUrl={item.source_url} title={item.title} category={item.primary_category} compact/>
    <dl className="card-facts">
      <div className="deadline-fact"><dt>报名截止</dt><dd>{fields.deadline}</dd></div>
      <div><dt>活动安排</dt><dd>{fields.schedule}</dd></div>
      <div><dt>活动地点</dt><dd>{fields.location}</dd></div>
    </dl>
    <p className="discovery-extra">{item.kind === "imported" ? '我的导入 · 仅本人可见' : item.kind === "collected" ? fields.bodyNote : "参考标注 · 待团队复核"}</p>
    {item.also_collected && <p className="discovery-extra">同一篇文章也有自动采集记录：<Link className="text-link" href={item.also_collected}>查看采集原文与报告</Link></p>}
    <div className="card-bottom">
      <div className="card-source">
        <span>{sourceLabel(item)}</span>
        <span>{published ? `发布于 ${formatDate(item.published_date)}` : "发布日期未知"}</span>
      </div>
      <div className="card-actions">
        <SourceLink className="text-link card-original-link" url={item.source_url}>查看原文</SourceLink>
        <Link className="text-link card-detail-link" href={item.href}>查看详情 →</Link>
      </div>
    </div>
  </article>;
}
