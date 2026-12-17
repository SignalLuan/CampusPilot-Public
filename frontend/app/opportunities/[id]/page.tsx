import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { getApi } from "@/lib/api";
import { ApiError } from "@/lib/api-core";
import { detailHref, formatDate, listHref, normalizeFilters, primaryCategoryLabel, statusPresentation, type SearchParams } from "@/lib/domain";
import { noticeOverview } from "@/lib/notice-presentation";
import type { DetailResponse } from "@/lib/types";
import { DetailContent } from "@/components/detail-content";
import { ErrorPanel, SourceLink, StatusBadge } from "@/components/ui";
import { FavoriteButton } from "@/components/favorites";
import { referenceDetailFavoriteKeys } from "@/lib/detail-favorites";
import {PersonalMatch} from "@/components/personal-match";
import {AskAssistantLink} from '@/components/assistant-selection';

export const dynamic = "force-dynamic";
export const metadata: Metadata = {title:"公告详情"};

export default async function OpportunityPage({params,searchParams}: {params:Promise<{id:string}>; searchParams:Promise<SearchParams>}) {
  const {id} = await params;
  const filters = normalizeFilters(await searchParams);
  // The collected feed only supplies the other favorite alias for the same article, so a
  // failed read there must not break the detail page.
  const [detailResult, updatesResult] = await Promise.allSettled([getApi().detail(id), getApi().updates()]);
  if (detailResult.status === "rejected") {
    if (detailResult.reason instanceof ApiError && detailResult.reason.code === "not_found") notFound();
    return <main id="main" className="page-shell error-page"><Link href={listHref(filters)} className="button button-secondary back-to-list">← 返回公告列表</Link><ErrorPanel retryHref={detailHref(id,filters)}/></main>;
  }
  const detail: DetailResponse = detailResult.value;
  const favoriteKeys = referenceDetailFavoriteKeys(detail, updatesResult.status === "fulfilled" ? updatesResult.value : null);
  const {item,extraction,source,notice_details} = detail;
  const overview = noticeOverview(item,notice_details?.coverage,extraction.capacity.maximum);
  return <main id="main" className="page-shell detail-page">
    <div className="detail-toolbar"><Link className="button button-secondary back-to-list" href={listHref(filters)}><span aria-hidden="true">←</span> 返回公告列表</Link><nav className="breadcrumb" aria-label="当前位置"><Link href={listHref(filters)}>公开机会</Link><span aria-hidden="true">/</span><span>公告详情</span></nav><SourceLink className="button button-primary source-button" url={source.url}>查看原公告</SourceLink></div>
    <div className="detail-favorite"><FavoriteButton ids={favoriteKeys} sourceUrl={source.url}/><AskAssistantLink href={`/opportunities/${id}`} title={item.title} url={source.url}/></div>
    <div className="detail-title"><div className="detail-title-tags"><span className="category-label">{primaryCategoryLabel(item.primary_category)}</span><StatusBadge status={item.temporal_status}/></div><h1>{item.title}</h1><p>{item.publisher ?? "发布单位未注明"}<span>发布于 {formatDate(item.published_date)}</span></p></div>
    <div className={`temporal-note ${statusPresentation(item.temporal_status).className}`}><strong>{statusPresentation(item.temporal_status).label}</strong><p>{statusPresentation(item.temporal_status).explanation}</p></div>
    <PersonalMatch articleKey={`reference:${id}`} sourceUrl={source.url} title={item.title} category={item.primary_category}/>
    <div className="detail-grid"><DetailContent extraction={extraction} source={source} noticeDetails={notice_details} summary={item.content_summary}/><aside className="detail-sidebar"><div className="detail-summary"><span className="eyebrow">公告速览</span><div className="summary-deadline"><span>申请截止</span><p>{overview.deadline}</p></div><dl><div><dt>活动安排</dt><dd>{overview.schedule}</dd></div><div><dt>活动地点</dt><dd>{overview.location}</dd></div><div><dt>招募名额</dt><dd>{overview.capacity}</dd></div><div><dt>时效核对至</dt><dd>{formatDate(detail.as_of)}<span className="summary-timezone">北京时间</span></dd></div></dl><SourceLink className="button button-primary source-button" url={source.url}/><p className="summary-provenance">AI 辅助参考 · 待团队复核<br/>申请资格请逐项核对原公告。</p></div><nav className="detail-navigation" aria-label="详情章节"><span>本页内容</span>{notice_details?.sections.map(section => <a key={section.id} href={`#notice-${section.id}`}>{section.title}</a>)}<a href="#eligibility">申请条件</a><a href="#dates">关键日期</a><a href="#materials">申请材料</a><a href="#application">申请方式</a><a href="#other-information">名额、费用与联系</a>{notice_details && <a href="#coverage">整理与读取范围</a>}<a href="#source">公告来源</a></nav><Link className="back-link" href={listHref(filters)}>返回公告列表</Link></aside></div>
  </main>;
}
