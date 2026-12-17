import assert from "node:assert/strict";
import test from "node:test";
import {ApiError, parseDetailResponse, parseListResponse} from "../lib/api-core.ts";
import {noticeDetails, noticeItem, noticePayload, noticeSummary} from "./notice-fixture.ts";

test("retains descriptive list summaries without creating aggregate dates or places", () => {
  const result = parseListResponse({as_of:"2026-11-26",data_mode:"reviewed_public_samples",items:[{...noticeItem,content_summary:noticeSummary}],total:1});
  assert.deepEqual(result.items[0].content_summary, noticeSummary);
  assert.equal(result.items[0].location, null);
  assert.equal(result.items[0].event_start_date, null);
  assert.equal(result.items[0].application_deadline, null);
});

test("retains every role fact, contest stage, submission link and reading boundary", () => {
  const result = parseDetailResponse(noticePayload());
  assert.deepEqual(result.notice_details, noticeDetails);
  assert.equal(result.notice_details?.sections[0].items.length, 4);
  assert.equal(result.notice_details?.sections[0].items[0].facts[0].value, "11月29日 8:00—12:00");
  assert.equal(result.notice_details?.sections[1].items[0].facts[2].value, "另行通知");
  assert.equal(result.notice_details?.sections[1].items[0].links[0].url, "https://forms.qq.com/synthetic-public-entry");
  assert.deepEqual(result.notice_details?.coverage.unread, ["附件尚未读取"]);
  assert.equal(Object.keys(result.extraction).length, 18);
});

test("accepts absent or null supplemental fields for historical API responses", () => {
  for (const supplemental of [undefined,null]) {
    const payload:Record<string,unknown> = noticePayload();
    payload.notice_details = supplemental;
    payload.item = {...noticeItem,content_summary:supplemental};
    const result = parseDetailResponse(payload);
    assert.equal(result.notice_details, null);
    assert.equal(result.item.content_summary, null);
  }
});

test("rejects malformed summary and detail structures instead of silently dropping them", () => {
  const invalidDetails:unknown[] = [
    {...noticeDetails,schema_version:2},
    {...noticeDetails,summary:{...noticeSummary,location:17}},
    {...noticeDetails,sections:[{...noticeDetails.sections[0],id:"Bad ID"}]},
    {...noticeDetails,sections:[noticeDetails.sections[0],noticeDetails.sections[0]]},
    {...noticeDetails,sections:[{...noticeDetails.sections[0],items:[{...noticeDetails.sections[0].items[0],facts:[{label:"地点",value:null}]}]}]},
    {...noticeDetails,sections:[{...noticeDetails.sections[0],items:[{...noticeDetails.sections[0].items[0],evidence:[]}]}]},
    {...noticeDetails,coverage:{...noticeDetails.coverage,unread:[false]}},
    {...noticeDetails,coverage:{...noticeDetails.coverage,not_stated:["event_period"]}},
    {...noticeDetails,coverage:{...noticeDetails.coverage,contact_status:"hidden"}},
    {...noticeDetails,coverage:{...noticeDetails.coverage,body_scope:""}},
  ];
  for (const details of invalidDetails) {
    assert.throws(() => parseDetailResponse({...noticePayload(),notice_details:details}), (error:unknown) => error instanceof ApiError && error.code === "invalid_response");
  }
  for (const summary of [{...noticeSummary,schedule:[]},{location:null,schedule:null},false]) {
    assert.throws(() => parseListResponse({as_of:"2026-11-26",data_mode:"reviewed_public_samples",items:[{...noticeItem,content_summary:summary}],total:1}),ApiError);
  }
});

test("rejects dangerous supplemental links and evidence not contiguous in the saved source", () => {
  for (const url of ["javascript:alert(1)","http://localhost/private","https://user:pass@example.edu/form","http://127.1/form"]) {
    const payload = noticePayload();
    payload.notice_details.sections[1].items[0].links[0].url = url;
    assert.throws(() => parseDetailResponse(payload),ApiError);
  }
  const payload = noticePayload();
  payload.notice_details.sections[0].items[0].evidence = [{excerpt:"东门，20人，11月29日"}];
  assert.throws(() => parseDetailResponse(payload),ApiError);
});
