import Link from "next/link";
import { evidenceExcerpts, safeSourceUrl, statusPresentation, type Evidence, type TemporalStatus } from "@/lib/domain";

export function StatusBadge({status}: {status:TemporalStatus}) {
  const presentation = statusPresentation(status);
  return <span className={`status-badge ${presentation.className}`}>{presentation.label}</span>;
}

export function EvidenceDisclosure({evidence}: {evidence:readonly Evidence[] | null | undefined}) {
  const excerpts = evidenceExcerpts(evidence);
  if (!excerpts.length) return null;
  return <details className="evidence"><summary>查看原文依据 <span>{excerpts.length} 段</span></summary><div className="evidence-content">{excerpts.map((excerpt, index) => <blockquote key={index}>{excerpt}</blockquote>)}</div></details>;
}

export function SourceLink({url, children="查看原公告", className="text-link"}: {url:string | null; children?:React.ReactNode; className?:string}) {
  const safeUrl = safeSourceUrl(url);
  return safeUrl ? <a className={className} href={safeUrl} target="_blank" rel="noopener noreferrer">{children}<span className="sr-only">（在新标签页打开）</span></a> : <span className="muted">原公告链接待核验</span>;
}

export function ErrorPanel({retryHref="/"}: {retryHref?:string}) {
  return <div className="state-panel" role="status"><span className="state-symbol" aria-hidden="true">!</span><h2>暂时无法读取公告</h2><p>公告暂时无法读取，请稍后重新加载。</p><a className="button button-primary" href={retryHref}>重新加载</a></div>;
}

export function EmptyPanel() {
  return <div className="state-panel"><svg className="empty-symbol" viewBox="0 0 48 48" fill="none" aria-hidden="true"><rect x="9" y="7" width="30" height="35" rx="5" stroke="currentColor" strokeWidth="1.5"/><path d="M17 17h14M17 24h14M17 31h7" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round"/></svg><h2>没有符合条件的公告</h2><p>试试更简短的关键词，或放宽类别。</p><Link className="button button-secondary" href="/discover">清除筛选</Link></div>;
}
