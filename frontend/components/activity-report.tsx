import {activityEvidenceSource,activityPresentation,importPresentation,sectionEvidence,type ImportReport} from "@/lib/import-report";
import {CoverageReport} from "./coverage-report";
import {SourceLink} from "./ui";


export function ActivityReport({report,onRegenerate,regenerating=false}:{report:ImportReport;onRegenerate?:()=>void;regenerating?:boolean}) {
  const view=activityPresentation(report),reading=importPresentation(report);
  const activity=report.activity;
  const imageBased=activity?.status === "ready" && !report.body.text.trim() && reading.resourceGroups.textImages.some(resource=>resource.scope === "body");
  return <section className="activity-report" aria-labelledby={`activity-${report.id}`}>
    <header className="activity-heading"><span className="eyebrow">{report.origin==='automatic'?'自动发现':'主动导入'} · {reading.classification}</span><h2 id={`activity-${report.id}`}>{view.title}</h2><span className="status-badge status-unknown">{view.status}</span><p className="activity-boundary">{view.boundary}</p><SourceLink url={report.source_url}>查看原公告</SourceLink></header>
    {!activity && reading.poll && <div className="activity-notice" role="status"><p>导入记录已保存，正在后台读取和整理。可以前往其他页面，返回后继续查看进度。</p></div>}
    {!activity && !reading.poll && <div className="activity-notice"><h3>此记录尚未生成活动信息报告</h3><p>旧记录保留了来源读取检查。刷新只会回读已有记录；重新导入来源后，才能尝试整理活动概况、时间地点、条件与报名流程。</p>{onRegenerate && <button type="button" className="button button-primary" disabled={regenerating} onClick={onRegenerate}>{regenerating ? "正在建立新导入…" : "重新导入并生成活动报告"}</button>}</div>}
    {activity && activity.status !== "ready" && <div className="activity-notice" role="status"><p>{activity.status === "pending" ? "正在整理正文和图片文字，请等待保存结果。" : activity.status === "failed" ? "本次信息整理失败，不能据此判断原文缺少信息。" : "本次来源不足以生成信息报告，需查看原公告并核对读取缺口。"}</p>{activity.status === "failed" && <><p>{report.body.status === "read" ? "正文已保留，可以查看原公告或展开下方读取详情。" : "读取结果已保留，可以展开下方详情核对来源。"}</p>{activity.warnings.length>0 && <ul>{activity.warnings.map((warning,index)=><li key={index}>{warning}</li>)}</ul>}</>}{onRegenerate && !reading.poll && <button type="button" className="button button-secondary" disabled={regenerating} onClick={onRegenerate}>重新导入来源</button>}</div>}
    {(activity?.warnings.length || report.date_conflicts.length || report.body.status !== "read" || imageBased) ? <details className="activity-warnings"><summary>读取与核对说明</summary><ul>{imageBased ? <li>正文没有可提取文字，本报告依据图片识别文字整理，可能有误差，请核对原图。</li> : report.body.status !== "read" && <li>尚未取得可用正文，以下信息无法作为完整公告使用。</li>}{report.date_conflicts.length>0 && <li>已登记 {report.date_conflicts.length} 组日期冲突，具体时间需核对原文与发布方。</li>}{activity?.warnings.map((warning,index)=><li key={index}>{warning}</li>)}</ul></details> : null}
    {activity?.status === "ready" && <><nav className="activity-nav" aria-label="报告章节">{view.sections.map(section=><a className="text-link" key={section.id} href={`#activity-${report.id}-${section.id}`}>{section.title}</a>)}</nav><div className="activity-sections">{view.sections.map(section=>{
      const evidence=sectionEvidence(section);
      return <section key={section.id} id={`activity-${report.id}-${section.id}`} className="activity-section"><div className="activity-section-heading"><h3>{section.title}</h3></div>
        {section.keyPoints.length>0?<div className="activity-key-points">{section.keyPoints.map((point,index)=><p className="activity-key-point" key={index}>{point.text}</p>)}</div>:section.supplementaryPoints.length===0?<p className="unknown-text">{section.availability === "not_stated" ? "已读内容未提及。" : "暂未提取到明确信息，请查看原文。"}</p>:null}
        {section.keyPointsNote&&<p className="activity-key-note">{section.keyPointsNote}</p>}
        {section.supplementaryPoints.length>0&&<div className="activity-key-points activity-supplementary">{section.supplementaryPoints.map((point,index)=><p className="activity-key-point" key={index}>{point.text}</p>)}</div>}
        {evidence.length>0&&<details className="evidence section-evidence"><summary>查看原文依据与完整信息（{evidence.length} 段）</summary><div className="evidence-content">{evidence.map((quote,index)=>{const source=activityEvidenceSource(report,quote);return <div key={index}><blockquote>{quote.excerpt}</blockquote><p className="secondary-text">出处：{source.label}</p><SourceLink url={source.url}>查看依据来源</SourceLink></div>;})}</div></details>}
      </section>;
    })}</div></>}
    <details className="source-disclosure activity-inspection"><summary>读取检查与来源详情 · {reading.coverage} · 缺口 {report.gaps.length} 项 · 待核对图片 {reading.resourceGroups.unknownImages.length} 张</summary><CoverageReport report={report}/></details>
    <p className="secondary-text inspection-meta">最后保存：{report.updated_at} · {activity?.method === "deepseek" ? "DeepSeek 辅助整理" : "整理方式未记录"} · <a className="text-link" href={`/import?id=${encodeURIComponent(report.id)}`}>打开此报告</a></p>
  </section>;
}
