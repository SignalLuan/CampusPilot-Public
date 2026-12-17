import assert from "node:assert/strict";
import test from "node:test";
import { ApiError, createApiClient, parseDetailResponse, parseListResponse, resolveApiBaseUrl } from "../lib/api-core.ts";

const item = {id:"public_sample", title:"公开公告", category:"学术夏令营", publisher:null, location:null, published_date:null, application_deadline:null, event_start_date:"2026-07-11", event_end_date:null, temporal_status:"unknown", source_url:"https://example.edu/notice", annotation_status:"reference_reviewed", model_tested:false, manual_review_required:true};
const envelope = {as_of:"2026-11-25", data_mode:"reviewed_public_samples"};

test("accepts null summary fields without inferring a deadline from event dates", () => {
  const result = parseListResponse({...envelope, items:[item], total:1});
  assert.equal(result.items[0].application_deadline, null);
  assert.equal(result.items[0].temporal_status, "unknown");
  assert.equal(result.items[0].model_tested, false);
});

test("rejects malformed and unexpected data instead of substituting fake samples", () => {
  for (const payload of [null, {...envelope, items:[{...item, temporal_status:"报名中"}], total:1}, {...envelope, items:[], total:1}, {...envelope, items:[], total:0, data_mode:"demo"}]) {
    assert.throws(() => parseListResponse(payload), ApiError);
  }
});

test("restricts backend configuration to loopback origins", () => {
  assert.equal(resolveApiBaseUrl(undefined), "http://127.0.0.1:8000");
  assert.equal(resolveApiBaseUrl("http://localhost:8000/"), "http://localhost:8000");
  assert.equal(resolveApiBaseUrl("http://[::1]:8000"), "http://[::1]:8000");
  for (const input of ["https://api.example.com", "http://127.0.0.1.evil.example", "http://user:pass@localhost:8000", "http://localhost:8000/other", "http://localhost:8000/?token=private", "file:///tmp/data"]) {
    assert.throws(() => resolveApiBaseUrl(input), ApiError);
  }
});

test("requests the real HTTP endpoint with correctly encoded filters and no caching", async () => {
  const calls: {url:string; init:RequestInit | undefined}[] = [];
  const client = createApiClient("http://127.0.0.1:8000", async (input, init) => {
    calls.push({url:String(input), init});
    return Response.json({...envelope, items:[item], total:1});
  });
  await client.list({q:"地理 & 科研", category:"科研升学"});
  const url = new URL(calls[0].url);
  assert.equal(url.pathname, "/api/v1/opportunities");
  assert.equal(url.searchParams.get("q"), "地理 & 科研");
  assert.equal(url.searchParams.get("category"), "科研升学");
  assert.equal(url.searchParams.get("temporal_status"), null);
  assert.equal(calls[0].init?.cache, "no-store");
});

test("encodes a selected ID as a single path segment", async () => {
  let requested = "";
  const client = createApiClient(undefined, async (input) => {
    requested = String(input);
    return new Response("not found", {status:404});
  });
  await assert.rejects(client.detail("sample/../?q=private"), (error:unknown) => error instanceof ApiError && error.code === "not_found");
  assert.equal(new URL(requested).pathname, "/api/v1/opportunities/sample%2F..%2F%3Fq%3Dprivate");
  assert.equal(new URL(requested).search, "");
});

test("does not leak server responses, configuration, or network error text", async () => {
  const client = createApiClient(undefined, async () => new Response("C:/private/server/path secret=hidden", {status:500}));
  await assert.rejects(client.list({q:"",category:""}), (error:unknown) => error instanceof ApiError && error.message === "暂时无法读取公开公告");
  const offline = createApiClient(undefined, async () => {throw new Error("secret network details");});
  await assert.rejects(offline.list({q:"",category:""}), (error:unknown) => error instanceof ApiError && !error.message.includes("secret"));
});

test("detail preserves all deadline purposes, full qualification text and literal source evidence", () => {
  const deadline = (kind:string) => ({kind, raw_text:"不同用途的原文日期", date:"2026-06-29", normalized_at:null, timezone:null, timezone_basis:"unknown", applies_to:null, evidence:[{excerpt:"原文日期依据"}]});
  const detail = parseDetailResponse({...envelope, item, extraction:{
    title:"公开公告", publisher:null, category_label:"学术夏令营", published_date:null, published_at:null, location:null,
    capacity:{maximum:null, guaranteed_places:null, evidence:[]},
    deadlines:[deadline("application_materials_submission"), deadline("admitted_participant_confirmation")],
    event_period:{start_date:null,end_date:null,start_at:null,end_at:null,timezone:null,timezone_basis:"unknown",evidence:[]},
    admission_announcement:{raw_text:null,normalized_at:null,timezone:null,timezone_basis:"unknown",evidence:[]},
    eligibility:[{source_number:1,field:"资格",raw_requirement:"全部资格条件。".repeat(80),interpretation:null,assessment:"requires_manual_review",evidence:[{excerpt:"<b>原文，不应作为HTML执行</b>"}]}],
    required_materials:[], other_listed_materials:[], application:{questionnaire_url:null,questionnaire_specific_deadline:null,email:null,application_form_pdf:null,evidence_bundle_pdf:null,evidence_bundle_max_size_raw:null,evidence_bundle_max_bytes:null,application_form_filename_template:null,evidence_bundle_filename_template:null,email_subject_template:null,evidence:[]},
    costs:{provided:null,self_paid:null,application_fee:null,evidence:[]}, contact:{name:null,phone:null,email:null,evidence:[]},workload_estimate_hours:null,review_notes:[]
  }, source:{url:item.source_url,published_date:null,text:"<script>公开正文按文字展示</script>"}});
  assert.equal(detail.extraction.deadlines.length, 2);
  assert.equal(detail.extraction.deadlines[1].kind, "admitted_participant_confirmation");
  assert.equal(detail.extraction.eligibility[0].raw_requirement, "全部资格条件。".repeat(80));
  assert.equal(detail.source.text, "<script>公开正文按文字展示</script>");
});
