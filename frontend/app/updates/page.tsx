import Link from "next/link";
import {getApi} from "@/lib/api";
import {formatDate} from "@/lib/domain";
import {checkedTime,collectionIssue,collectionLabels,workerOnline} from "@/lib/updates";
import type {UpdatesResponse} from "@/lib/types";
import {ErrorPanel,SourceLink} from "@/components/ui";
import {LiveUpdates} from "@/components/live-updates";

export const dynamic="force-dynamic";

export default async function UpdatesPage(){
  let data:UpdatesResponse|null=null;
  try{data=await getApi().updates();}catch{}
  const online=data ? workerOnline(data.state) : false;
  const unfinished=data ? data.items.filter(item=>item.status==='failed'||item.status==='interrupted') : [];
  const pending=data ? data.items.filter(item=>(item.status==='queued'||item.status==='extracting')&&item.processing_reason!=='source_text_only') : [];
  return <main id="main" className="page-shell updates-page">
    <section className="updates-intro"><div><span className="eyebrow">COLLECTION STATUS</span><h1>采集状态。</h1><p>这里只报告采集与整理是否正常。所有公告统一在“发现机会”里浏览、收藏和查看详情。</p></div><div className="updates-intro-actions"><a href="/updates" className="button button-secondary">刷新状态</a><Link className="button button-primary" href="/discover">去发现机会</Link></div></section>
    {!data ? <ErrorPanel retryHref="/updates"/> : <>
      <section className="collection-overview" aria-label="采集状态概览"><div><span className={`collector-light ${online?"online":""}`}/><strong>{online?"定时检查运行中":"定时任务未连接"}</strong><p>每 {data.schedule.interval_seconds/3600} 小时检查 · 北京时间</p></div><div><strong>{data.total} 篇</strong><p>{data.pagination?'当前保留公告 · 已加载全部批次':'当前接口返回的公告'}</p></div><div><strong>{data.state.sources.length} 个来源</strong><p>大学官网公开文章与公众号补充</p></div></section>
      <p className="secondary-text">每小时检查可发现的公开文章，新关注公众号先尝试补读近一个月。{data.items.some(item=>item.processing_reason==='source_text_only')?'新增来源已保存原文，其 AI 报告尚未安排。':'原有来源保存后进入报告处理流程。'}{data.state.processing.analyzing?'当前正在处理报告。':''}</p>
      {data.state.processing.reason&&<p className="collection-warning" role="status">{data.state.processing.paused?'处理队列已暂停：':''}{data.state.processing.reason}</p>}
      <LiveUpdates enabled={pending.length>0}/>
      {online && !data.state.live_enabled && <p className="collection-warning">当前仅收集原文，AI 整理尚未开启。</p>}
      <div className="updates-grid"><section aria-labelledby="queue-heading">
        <div className="results-heading"><h2 id="queue-heading">整理队列</h2><span className="muted">失败与中断记录保留原文，可随时重看</span></div>
        <dl className="status-facts">
          <div><dt>正在整理</dt><dd>{data.state.processing.analyzing?"1 篇":`${pending.filter(item=>item.status==='extracting').length} 篇`}</dd></div>
          <div><dt>排队等待</dt><dd>{data.state.processing.queued} 篇</dd></div>
          <div><dt>未完成记录</dt><dd>{unfinished.length} 篇</dd></div>
          <div><dt>尚未核读的媒体或附件</dt><dd>{data.items.reduce((sum,item)=>sum+item.unread_resources.length,0)} 项</dd></div>
        </dl>
        {unfinished.length
          ? <ul className="unfinished-list">{unfinished.slice(0,8).map(item=><li key={item.id}>
              <div><strong>{item.title}</strong><p>{collectionLabels[item.status]}{item.processing_reason==='historical_backfill_text_only'?' · 历史补读，原文可读':item.processing_reason==='source_text_only'?' · 原文可读，尚未整理':item.processing_reason&&/[\u3400-\u9fff]/.test(item.processing_reason)?` · ${item.processing_reason}`:''}</p><p className="secondary-text">{item.publisher} · 发布日期 {formatDate(item.published_date)}</p></div>
              <Link className="text-link" href={`/updates/${item.id}`}>查看记录 →</Link>
            </li>)}</ul>
          : <p className="secondary-text" role="status">当前没有失败或中断的记录。</p>}
        {unfinished.length>8&&<p className="secondary-text">另有 {unfinished.length-8} 篇未完成记录仍保留在采集记录中，可在“发现机会”里用关键词搜索后打开详情。</p>}
      </section><aside className="collection-sources"><span className="eyebrow">正在关注</span><h2>{data.state.sources.length} 个采集来源</h2>{data.state.sources.map(source=><div className="collection-source" key={source.id}><SourceLink url={source.url}>{source.name}</SourceLink><p>最近检查：{checkedTime(source.last_checked)}</p><p>下次检查：{checkedTime(source.next_check)}</p>{source.article_count!==undefined&&<p>已保存 {source.article_count} 篇 · 读取未完成 {source.failed_candidates??0} 条</p>}{source.error_code && <p className="collection-source-error">{collectionIssue(source.error_code)}</p>}{!!source.failed_articles?.length&&<details><summary>查看未读到的文章</summary><ul>{source.failed_articles.map(article=><li key={article.url}><SourceLink url={article.url}>打开来源原文</SourceLink><p>{collectionIssue(article.error_code)}</p></li>)}</ul><p>若来源要求校内登录，请在原网站查看；微信文章可提供原始分享链接重试，仍可能受验证限制。</p></details>}</div>)}<p className="collection-footnote">检查大学官网公开文章与公众号补充。图片、附件、校内登录及微信外链会保留读取缺口；官网文章不代表公众号完整推送。</p><p className="collection-footnote">电脑保持唤醒、联网且采集任务运行时才会检查。未读候选：{data.state.unread_candidates} · 读取未完成：{data.state.failed_candidates} · 时间范围外正常跳过：{data.state.skipped_candidates??0}。</p></aside></div>
    </>}
  </main>;
}
