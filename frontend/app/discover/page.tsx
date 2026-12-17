import { getApi } from "@/lib/api";
import { formatDate, listHref, normalizeFilters, type SearchParams } from "@/lib/domain";
import { mergeDiscovery, sortByPublishedDate, type DiscoveryItem } from "@/lib/discovery";
import type { CollectedNotice, ListResponse, Opportunity, UpdatesResponse } from "@/lib/types";
import { FilterForm } from "@/components/filters";
import { DiscoverResults } from "@/components/discover-results";
import {assessStudentVisibility} from '@/lib/student-visibility';
import Link from "next/link";

export const dynamic = "force-dynamic";
export const metadata={title:'发现机会'};

export default async function OpportunitiesPage({searchParams}: {searchParams:Promise<SearchParams>}) {
  const params=await searchParams;
  const filters = normalizeFilters(params);
  const includeArchived=filters.scope==='all';
  const [reference, collected] = await Promise.allSettled([getApi().list({q:"",category:""}), getApi().updates()]);
  const samples: Opportunity[] = reference.status === "fulfilled" ? reference.value.items : [];
  const notices: CollectedNotice[] = collected.status === "fulfilled" ? collected.value.items : [];
  const list: ListResponse | null = reference.status === "fulfilled" ? reference.value : null;
  const updates: UpdatesResponse | null = collected.status === "fulfilled" ? collected.value : null;
  const bothFailed = reference.status === "rejected" && collected.status === "rejected";
  const all: DiscoveryItem[] = sortByPublishedDate(mergeDiscovery(samples, notices));
  const studentItems=all.filter(item=>assessStudentVisibility({title:item.title}).visibility!=='archive');
  return <main id="main" className="page-shell student-discover">
    <section className="hero" aria-labelledby="page-heading"><div className="hero-copy"><h1 id="page-heading">发现机会</h1></div></section>
    <nav className="discover-mode" aria-label="公告范围"><Link href={listHref({...filters,scope:undefined})} aria-current={!includeArchived?'page':undefined}>学生机会</Link><Link href={listHref({...filters,scope:'all'})} aria-current={includeArchived?'page':undefined}>全部公告（含历史）</Link></nav>
    <FilterForm filters={filters} includeArchived={includeArchived}/>
    <div className="source-summary" aria-label="列表来源构成">
      <span>{notices.length} 篇自动采集</span>
      <span>{samples.length} 篇参考样本</span>
      {updates && <span>{updates.state.processing.analyzing ? "正在整理新报告" : updates.state.processing.queued > 0 ? `队列中 ${updates.state.processing.queued} 篇` : "整理队列空闲"}</span>}
      <Link className="text-link" href="/updates">查看采集状态</Link>
    </div>
    {reference.status === "rejected" && !bothFailed && <p className="collection-warning" role="status">参考样本暂时读取失败，自动采集与你的导入记录仍可查看。这是读取故障，不代表没有参考样本。</p>}
    {collected.status === "rejected" && !bothFailed && <p className="collection-warning" role="status">自动采集列表暂时读取失败，参考样本与你的导入记录仍可查看。这是读取故障，不代表没有采集到公告。</p>}
    <div className="workspace-grid">
      <section className="results" aria-labelledby="results-heading">
        <DiscoverResults items={all} filters={filters} bothFailed={bothFailed}/>
        {list && <p className="secondary-text">参考样本时效核对至 <time dateTime={list.as_of}>{formatDate(list.as_of)}</time> · 北京时间</p>}
      </section>
    </div>
    {!includeArchived&&<p className="archive-note">{all.length-studentItems.length} 篇内部活动或回顾内容保留在“全部公告”中；其余内容仍需核对参与要求。</p>}
  </main>;
}
