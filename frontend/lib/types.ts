import type { Category, DeadlineKind, Evidence, PrimaryCategory, TemporalStatus } from "./domain";
import type { ImportReport } from "./import-report";

export type ContentSummary = {location:string | null; schedule:string | null; capacity:string | null};
export type NotStatedField = "application_deadline" | "location" | "capacity" | "costs" | "materials" | "workload";
export type NoticeCoverage = {
  body_scope:string;
  unread:string[];
  omitted:string[];
  not_stated:NotStatedField[];
  contact_status:"published" | "not_provided" | "redacted" | "unknown";
};
export type NoticeDetails = {
  schema_version:1;
  summary:ContentSummary;
  sections:{id:string; title:string; items:{title:string; facts:{label:string; value:string}[]; links:{label:string; url:string}[]; evidence:Evidence[]}[]}[];
  coverage:NoticeCoverage;
};

export type Opportunity = {
  id: string;
  title: string;
  category: Category;
  publisher: string | null;
  location: string | null;
  published_date: string | null;
  application_deadline: string | null;
  deadline_conflict?: boolean;
  event_start_date: string | null;
  event_end_date: string | null;
  temporal_status: TemporalStatus;
  source_url: string;
  annotation_status: "reference_reviewed";
  primary_category: PrimaryCategory;
  model_tested: boolean;
  manual_review_required: boolean;
  content_summary: ContentSummary | null;
};
export type Deadline = {
  kind: DeadlineKind; raw_text: string; date: string | null; normalized_at: string | null;
  timezone: string | null; timezone_basis: string; applies_to: string | null; evidence: Evidence[];
};
export type Eligibility = {
  source_number: number | null; field: string; raw_requirement: string; interpretation: string | null;
  assessment: string; evidence: Evidence[];
};
export type Material = {
  name: string; raw_requirement: string; count: number | null; signature: string | null; certification: string | null;
  accepted_examples: string[]; mandatory_for_all_applicants: boolean | null; note: string | null; evidence: Evidence[];
};
export type Extraction = {
  title: string | null; publisher: string | null; category_label: Category; published_date: string | null; published_at: string | null; location: string | null;
  capacity: {maximum: number | null; guaranteed_places: number | null; evidence: Evidence[]};
  deadlines: Deadline[];
  event_period: {start_date: string | null; end_date: string | null; start_at: string | null; end_at: string | null; timezone: string | null; timezone_basis: string; evidence: Evidence[]};
  admission_announcement: {raw_text: string | null; normalized_at: string | null; timezone: string | null; timezone_basis: string; evidence: Evidence[]};
  eligibility: Eligibility[];
  required_materials: Material[];
  other_listed_materials: Material[];
  application: {
    questionnaire_url: string | null; questionnaire_specific_deadline: string | null; email: string | null;
    application_form_pdf: string | null; evidence_bundle_pdf: string | null; evidence_bundle_max_size_raw: string | null;
    evidence_bundle_max_bytes: number | null; application_form_filename_template: string | null;
    evidence_bundle_filename_template: string | null; email_subject_template: string | null; evidence: Evidence[];
  };
  costs: {provided: string | null; self_paid: string | null; application_fee: string | null; evidence: Evidence[]};
  contact: {name: string | null; phone: string | null; email: string | null; evidence: Evidence[]};
  workload_estimate_hours: number | null;
  review_notes: string[];
};
export type ListResponse = {items: Opportunity[]; total: number; as_of: string; data_mode: "reviewed_public_samples"};
export type DetailResponse = {
  item: Opportunity; extraction: Extraction; source: {url: string; published_date: string | null; text: string; inspection: ImportReport | null};
  notice_details: NoticeDetails | null;
  as_of: string; data_mode: "reviewed_public_samples";
};

export type CollectedNotice = {
  body_text_available?:boolean;
  id:string; url:string; title:string; publisher:string; published_date:string|null; primary_category:PrimaryCategory;
  status:"queued"|"extracting"|"validated"|"needs_review"|"failed"|"interrupted";
  revision:number; first_seen:string; updated_at:string; core_passed:boolean;
  report_id:string|null; processing_reason:string|null;queue_position:number|null;
  schedule_preview:string[];
  human_review_status:"pending"; coverage:"web_body_only"; location:string|null;
  unread_resources:{url:string|null}[]; deadlines:Deadline[]; event_period:Extraction["event_period"]|null;
};
export type CollectedDetail = CollectedNotice & {source_text:string; eligibility:Eligibility[]; review_notes:string[];report:import('./import-report').ImportReport|null};
export type CollectionState = {
  paid_paused:boolean; heartbeat:string|null; live_enabled:boolean; watch_enabled:boolean;
  unread_candidates:number; failed_candidates:number; skipped_candidates?:number;
  processing:{running:boolean;queued:number;analyzing:boolean;paused:boolean;reason:string|null};
  sources:{id:string; name:string; url:string; last_checked:string|null; next_check:string|null; error_code:string|null;article_count?:number;failed_candidates?:number;skipped_candidates?:number;failed_articles?:{url:string;error_code:string}[]}[];
};
export type UpdatesPagination = {offset:number;limit:number;total:number;has_more:boolean};
export type UpdatesResponse = {mode:"automatically_collected";items:CollectedNotice[];total:number;pagination?:UpdatesPagination;schedule:{interval_seconds:number;daily_call_limit:number|null};state:CollectionState};
