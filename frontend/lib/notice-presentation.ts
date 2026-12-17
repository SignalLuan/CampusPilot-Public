import type {Extraction, NoticeCoverage, NotStatedField, Opportunity} from "./types.ts";
import {evidenceExcerpts, formatDeadline, formatPeriod, type Evidence} from "./domain.ts";

export function applicationEmailInstructions(email:string | null, evidence:readonly Evidence[]):string[] {
  if (!email) return [];
  const instructions = evidenceExcerpts(evidence).filter(excerpt => excerpt.includes(email));
  return instructions.length ? instructions : ["使用方式需核对原文"];
}

export function fieldAvailability(coverage:NoticeCoverage | null | undefined, field:NotStatedField):string {
  return coverage?.not_stated.includes(field) ? "原文未提供" : "待核对原文";
}
export function eventSchedule(event:Extraction["event_period"]):string {
  const excerpts=evidenceExcerpts(event.evidence);
  // Show source precision for clocks and approximate dates; ISO padding is not a claim of source precision.
  if(excerpts.length && (event.start_at || event.end_at || (!event.start_date && !event.end_date))) return excerpts.join("\n");
  return event.start_date || event.end_date ? formatPeriod(event.start_date,event.end_date) : "待核对原文";
}
export function contactAvailability(status:NoticeCoverage["contact_status"] | undefined):string {
  return {
    not_provided:"原文未提供公开报名联系方式",
    redacted:"公开联系方式已隐去，请查阅原公告",
    published:"原文已提供公开联系方式，具体内容待核对原文",
    unknown:"公开联系方式待核对原文",
  }[status ?? "unknown"];
}
export function noticeOverview(item:Opportunity, coverage?:NoticeCoverage | null, maximum:number | null = null) {
  return {
    location:item.content_summary?.location ?? item.location ?? fieldAvailability(coverage,"location"),
    schedule:item.content_summary?.schedule ?? (item.event_start_date || item.event_end_date ? formatPeriod(item.event_start_date,item.event_end_date) : "待核对原文"),
    capacity:item.content_summary?.capacity ?? (maximum === null ? fieldAvailability(coverage,"capacity") : `${maximum} 人`),
    deadline:item.deadline_conflict ? "日期存在冲突，请核对原文" : item.application_deadline ? formatDeadline(item.application_deadline) : fieldAvailability(coverage,"application_deadline"),
  };
}
