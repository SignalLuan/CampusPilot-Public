import { DEADLINE_LABELS, formatDate, formatDeadline, formatPeriod, safeSourceUrl } from "@/lib/domain";
import { applicationEmailInstructions, contactAvailability, fieldAvailability, eventSchedule } from "@/lib/notice-presentation";
import type { ContentSummary, Extraction, Material, NoticeDetails, NotStatedField } from "@/lib/types";
import { EvidenceDisclosure, SourceLink } from "./ui";
import { CoverageReport } from "./coverage-report";
import { importPresentation, type ImportReport } from "@/lib/import-report";

function DetailSection({id, title, subtitle, children}: {id:string; title:string; subtitle?:string; children:React.ReactNode}) {
  return <section id={id} className="detail-section"><div className="detail-section-heading"><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>{children}</section>;
}
function Materials({items}: {items:Material[]}) {
  return <ul className="requirements-list">{items.map((material,index) => <li key={index}><h3>{material.name}</h3><p className="raw-text">{material.raw_requirement}</p><dl className="supplement-facts"><div><dt>适用范围</dt><dd>{material.mandatory_for_all_applicants === true ? "所有申请者" : material.mandatory_for_all_applicants === false ? "按原文条件提交" : "未明确"}</dd></div>{material.count !== null && <div><dt>份数</dt><dd>{material.count}</dd></div>}{material.signature && <div><dt>签名要求</dt><dd>{material.signature}</dd></div>}{material.certification && <div><dt>认证要求</dt><dd>{material.certification}</dd></div>}{material.accepted_examples.length > 0 && <div><dt>公告所列示例</dt><dd>{material.accepted_examples.join("；")}</dd></div>}</dl>{material.note && <p className="secondary-text">{material.note}</p>}<EvidenceDisclosure evidence={material.evidence}/></li>)}</ul>;
}

const COVERAGE_FIELD_LABELS:Record<NotStatedField,string> = {application_deadline:"申请截止",location:"活动地点",capacity:"招募名额",costs:"费用说明",materials:"申请材料",workload:"工作量"};

export function DetailContent({extraction, source, noticeDetails, summary}: {extraction:Extraction; source:{url:string;published_date:string|null;text:string;inspection?:ImportReport|null}; noticeDetails:NoticeDetails | null; summary:ContentSummary | null}) {
  const coverage = noticeDetails?.coverage;
  const missing = (field:NotStatedField) => fieldAvailability(coverage,field);
  const application = extraction.application;
  const applicationFields: [string,string | null][] = [["问卷登记截止说明",application.questionnaire_specific_deadline],["申请表要求",application.application_form_pdf],["证明材料要求",application.evidence_bundle_pdf],["材料大小限制",application.evidence_bundle_max_size_raw],["申请表文件名",application.application_form_filename_template],["证明材料文件名",application.evidence_bundle_filename_template],["邮件主题",application.email_subject_template]];
  const hasApplication = applicationFields.some(([,value]) => value !== null) || application.questionnaire_url !== null || application.email !== null;
  const contactFields = [["联系人",extraction.contact.name],["联系电话",extraction.contact.phone],["联系邮箱",extraction.contact.email]].filter(([,value]) => value !== null);
  const eventTime = summary?.schedule ?? eventSchedule(extraction.event_period);
  return <div className="detail-sections">
    <DetailSection id="dates" title="关键日期" subtitle="申请、登记与录取后确认分别展示，请留意每个日期的用途。">
      <div className="event-period"><span>活动安排</span><p>{eventTime}</p><EvidenceDisclosure evidence={extraction.event_period.evidence}/></div>
      {extraction.deadlines.length ? <ul className="deadline-list">{extraction.deadlines.map((deadline,index) => <li key={index}><div className="date-heading"><h3>{DEADLINE_LABELS[deadline.kind]}</h3><span>{formatDeadline(deadline.normalized_at ?? deadline.date)}</span></div><p className="raw-text">{deadline.raw_text}</p>{deadline.applies_to && <p className="secondary-text">适用对象：{deadline.applies_to}</p>}{deadline.timezone_basis === "context_inferred" && <p className="secondary-text">时区由上下文推定，请核对原文。</p>}<EvidenceDisclosure evidence={deadline.evidence}/></li>)}</ul> : <p className="unknown-text">申请截止：{missing("application_deadline")}。截止状态仍需核验。</p>}
      {extraction.admission_announcement.raw_text && <div className="admission-note"><h3>录取结果通知</h3><p className="raw-text">{extraction.admission_announcement.raw_text}</p><EvidenceDisclosure evidence={extraction.admission_announcement.evidence}/></div>}
    </DetailSection>
    {source.inspection && <DetailSection id="inspection" title="来源读取检查" subtitle="显示同来源最近一次保存的检查；查看详情不会重新抓取官网。">
      <p>{importPresentation(source.inspection).coverage} · 读取缺口 {source.inspection.gaps.length} 项 · 日期冲突 {source.inspection.date_conflicts.length} 组</p>
      {source.inspection.body.reason && <p className="unknown-text">{source.inspection.body.reason}</p>}
      <a className="text-link" href={`/import?id=${encodeURIComponent(source.inspection.id)}`}>打开活动信息与来源报告</a>
      <details className="source-disclosure"><summary>在此展开读取范围、缺口与日期出处</summary><CoverageReport report={source.inspection}/></details>
    </DetailSection>}
    {noticeDetails && <>
      <div className="notice-intro"><span className="eyebrow">公开公告细节</span><p>以下按岗位、分组或阶段保留原文安排，标题与速览为整理说明。AI 辅助参考，待团队复核。</p></div>
      {noticeDetails.sections.map(section => <DetailSection key={section.id} id={`notice-${section.id}`} title={section.title}>
        <div className="notice-items">{section.items.map((entry,index) => <article key={index} className="notice-item"><div className="notice-item-heading"><span className="notice-item-index" aria-hidden="true">{String(index+1).padStart(2,"0")}</span><h3>{entry.title}</h3></div>{entry.facts.length > 0 && <dl className="notice-facts">{entry.facts.map((fact,factIndex) => <div key={factIndex}><dt>{fact.label}</dt><dd>{fact.value}</dd></div>)}</dl>}{entry.links.length > 0 && <ul className="notice-links" aria-label={`${entry.title}的公开入口`}>{entry.links.map((link,linkIndex) => <li key={linkIndex}><SourceLink url={link.url}>{link.label}</SourceLink></li>)}</ul>}<EvidenceDisclosure evidence={entry.evidence}/></article>)}</div>
      </DetailSection>)}
    </>}
    <DetailSection id="eligibility" title="申请条件" subtitle="以下为已整理的参与条件；具体资格与例外请核对原公告。">
      {extraction.eligibility.length ? <ul className="requirements-list eligibility-list">{extraction.eligibility.map((entry,index) => <li key={index}><span className="requirement-label">{entry.source_number !== null ? `原文条件 ${entry.source_number}` : "资格条件"}{/[\u3400-\u9fff]/.test(entry.field) && entry.field.length <= 80 ? ` · ${entry.field}` : ""}</span><p className="raw-text">{entry.raw_requirement}</p>{entry.interpretation && <p className="interpretation"><span>参考说明</span>{entry.interpretation}</p>}<EvidenceDisclosure evidence={entry.evidence}/></li>)}</ul> : <p className="unknown-text">当前参考标注未记录明确的申请条件，请核对原公告。</p>}
    </DetailSection>
    <DetailSection id="materials" title="申请材料" subtitle="以下为已整理的材料，不代表完整要求清单；具体格式、义务与限制请查看原公告。">
      {extraction.required_materials.length ? <Materials items={extraction.required_materials}/> : <p className="unknown-text">申请材料要求：{missing("materials")}。</p>}
      {extraction.other_listed_materials.length > 0 && <div className="other-materials"><h3 className="subsection-title">公告提及的其他材料</h3><Materials items={extraction.other_listed_materials}/></div>}
    </DetailSection>
    <DetailSection id="application" title="申请方式">
      {hasApplication ? <><dl className="information-table">{application.email && <div><dt>公告所列邮箱</dt><dd><p>{application.email}</p>{applicationEmailInstructions(application.email,application.evidence).map((instructions,index) => <p className="secondary-text" key={index}>{instructions}</p>)}</dd></div>}{applicationFields.filter(([,value]) => value !== null).map(([label,value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}{application.questionnaire_url && <div><dt>问卷或登记入口</dt><dd>{safeSourceUrl(application.questionnaire_url) ? <SourceLink url={application.questionnaire_url}>查看公告所列登记链接</SourceLink> : <span>链接待核验，请查阅原公告。</span>}</dd></div>}</dl><EvidenceDisclosure evidence={application.evidence}/></> : <p className="unknown-text">当前参考标注未记录申请方式，请查阅原公告。</p>}
    </DetailSection>
    <DetailSection id="other-information" title="名额、费用与联系">
      <dl className="information-table">{summary?.capacity ? <div><dt>招募名额</dt><dd>{summary.capacity}</dd></div> : <div><dt>名额上限</dt><dd>{extraction.capacity.maximum === null ? missing("capacity") : `${extraction.capacity.maximum} 人`}</dd></div>}{summary?.capacity && extraction.capacity.maximum !== null && <div><dt>名额上限</dt><dd>{extraction.capacity.maximum} 人</dd></div>}{extraction.capacity.guaranteed_places !== null && <div><dt>保证名额</dt><dd>{extraction.capacity.guaranteed_places} 人</dd></div>}<div><dt>工作量</dt><dd>{extraction.workload_estimate_hours === null ? missing("workload") : `${extraction.workload_estimate_hours} 小时（参考估计）`}</dd></div></dl><EvidenceDisclosure evidence={extraction.capacity.evidence}/>
      <dl className="information-table"><div><dt>主办方提供</dt><dd>{extraction.costs.provided ?? missing("costs")}</dd></div><div><dt>自行承担</dt><dd>{extraction.costs.self_paid ?? missing("costs")}</dd></div><div><dt>申请费用</dt><dd>{extraction.costs.application_fee ?? missing("costs")}</dd></div></dl><EvidenceDisclosure evidence={extraction.costs.evidence}/>
      <div className="contact-information"><h3 className="subsection-title">公开报名联系</h3>{contactFields.length > 0 ? <dl className="information-table">{contactFields.map(([label,value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl> : <p className="unknown-text">{contactAvailability(coverage?.contact_status)}</p>}<EvidenceDisclosure evidence={extraction.contact.evidence}/></div>
    </DetailSection>
    {extraction.review_notes.length > 0 && <DetailSection id="review-notes" title="整理备注" subtitle="以下为参考标注中的说明与待核验事项，仍待团队复核。"><ul className="review-notes">{extraction.review_notes.map((note,index) => <li className="raw-text" key={index}>{note}</li>)}</ul></DetailSection>}
    {coverage && <DetailSection id="coverage" title="整理与读取范围" subtitle="读取边界与原文缺项分别记录；尚未读取或主动省略的内容不视为原文未提供。"><dl className="coverage-facts"><div><dt>已整理范围</dt><dd>{coverage.body_scope}</dd></div><div><dt>尚未读取</dt><dd>{coverage.unread.length > 0 ? <ul>{coverage.unread.map((entry,index) => <li key={index}>{entry}</li>)}</ul> : "未记录尚未读取的项目"}</dd></div><div><dt>主动省略</dt><dd>{coverage.omitted.length > 0 ? <ul>{coverage.omitted.map((entry,index) => <li key={index}>{entry}</li>)}</ul> : "未记录主动省略的项目"}</dd></div>{coverage.not_stated.length > 0 && <div><dt>原文未提供</dt><dd>{coverage.not_stated.map(field => COVERAGE_FIELD_LABELS[field]).join("、")}</dd></div>}</dl></DetailSection>}
    <DetailSection id="source" title="公告来源" subtitle="以下为已保存的公开来源文本，以纯文字展示；读取范围见下方说明。"><div className="source-heading"><p>{source.published_date ? `发布于 ${formatDate(source.published_date)}` : "发布日期待核对原文"}</p><SourceLink url={source.url}/></div><div className="source-scope"><strong>来源文本范围</strong><p>{coverage?.body_scope ?? "已保存的公开正文；图片或附件的核读状态待核对原文。"}</p><p>来源文本可能包含带出处说明的图片文字转录，具体以范围说明和转录标记为准。</p></div><details className="source-disclosure"><summary>展开已保存的来源文本</summary><div className="source-text">{source.text}</div></details></DetailSection>
  </div>;
}
