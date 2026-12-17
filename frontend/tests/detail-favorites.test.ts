import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { parseCollectedDetail, parseDetailResponse, parseListResponse, parseUpdatesResponse } from "../lib/api-core.ts";
import { collectedDetailFavoriteKeys, favoriteKeysFor, referenceDetailFavoriteKeys } from "../lib/detail-favorites.ts";
import { favoriteKeyOf } from "../lib/discovery.ts";
import { readFavorites, toggleArticleFavorite } from "../lib/favorites.ts";
import { noticeItem, noticePayload, noticeSummary } from "./notice-fixture.ts";

const SHARED = "https://www.sysu.edu.cn/news/shared.htm";
const NOTICE_ID = "a1b2c3d4e5f60718293a4b5c6d7e8f90";
const noticeKey = favoriteKeyOf({ kind: "collected", id: NOTICE_ID });

function updatesPayload(url: string, id = NOTICE_ID) {
  return {
    mode: "automatically_collected",
    total: 1,
    schedule: { interval_seconds: 3600, daily_call_limit: null },
    state: {
      paid_paused: false, live_enabled: true, watch_enabled: true, heartbeat: "2026-11-27T08:00:00+00:00",
      unread_candidates: 0, failed_candidates: 0,
      processing: { running: true, queued: 0, analyzing: false, paused: false, reason: null },
      sources: [{ id: "wx-sysu-jwb", name: "教务部", url: "https://mp.weixin.qq.com/", last_checked: null, next_check: null, error_code: null }],
    },
    items: [{
      id, url, title: "同一条公开公告", publisher: "教务部", published_date: "2026-11-20",
      status: "validated", revision: 1, first_seen: "2026-11-20T08:00:00+00:00", updated_at: "2026-11-20T09:00:00+00:00",
      core_passed: true, report_id: null, processing_reason: null, queue_position: null,
      schedule_preview: [], location: null, deadlines: [], event_period: null,
      human_review_status: "pending", coverage: "web_body_only", unread_resources: [],
    }],
  };
}

function collectedDetailPayload(url: string, id = NOTICE_ID) {
  return {
    ...updatesPayload(url, id).items[0],
    source_text: "公开公告正文。",
    eligibility: [],
    review_notes: [],
    report: null,
  };
}

function listPayload(url: string) {
  return {
    as_of: "2026-11-26", data_mode: "reviewed_public_samples", total: 1,
    items: [{
      ...noticeItem, source_url: url, category: "校园活动", content_summary: noticeSummary,
      application_deadline: null, event_start_date: null, event_end_date: null,
    }],
  };
}

test("the reference detail page answers to both ids when the article is also collected", () => {
  const detail = parseDetailResponse(noticePayload());
  const keys = referenceDetailFavoriteKeys(detail, parseUpdatesResponse(updatesPayload(detail.item.source_url)));
  assert.deepEqual(keys, [detail.item.id, noticeKey], "its own id first, the collected alias second");

  // Cancelling from this page clears the whole article, not half of it.
  let raw: string | null = JSON.stringify({ version: 1, ids: [...keys, "003_SYSU_VOLUNTEER_3217"] });
  const store = { getItem: () => raw, setItem: (_key: string, next: string) => { raw = next; } };
  assert.deepEqual(toggleArticleFavorite(store, keys).ids, ["003_SYSU_VOLUNTEER_3217"]);
  assert.deepEqual(readFavorites(store).ids, ["003_SYSU_VOLUNTEER_3217"], "an unrelated favorite survives");
});

test("the collected detail page answers to both ids when a sample uses the same article url", () => {
  const detail = parseCollectedDetail(collectedDetailPayload(SHARED));
  const keys = collectedDetailFavoriteKeys(detail, parseListResponse(listPayload(SHARED)));
  assert.deepEqual(keys, [noticeKey, noticeItem.id], "the collected id first, the sample alias second");
  assert.equal(keys.length, 2);

  let raw: string | null = JSON.stringify({ version: 1, ids: keys });
  const store = { getItem: () => raw, setItem: (_key: string, next: string) => { raw = next; } };
  assert.deepEqual(toggleArticleFavorite(store, keys).ids, [], "cancelling from the collected side clears both");
});

test("detail pages fall back to their own id when the other feed is unavailable or holds a different article", () => {
  const reference = parseDetailResponse(noticePayload());
  assert.deepEqual(referenceDetailFavoriteKeys(reference, null), [reference.item.id]);
  assert.deepEqual(referenceDetailFavoriteKeys(reference, parseUpdatesResponse(updatesPayload("https://mp.weixin.qq.com/s/other"))), [reference.item.id]);

  const collected = parseCollectedDetail(collectedDetailPayload(SHARED));
  assert.deepEqual(collectedDetailFavoriteKeys(collected, null), [noticeKey]);
  assert.deepEqual(collectedDetailFavoriteKeys(collected, parseListResponse(listPayload("https://www.sysu.edu.cn/news/other.htm"))), [noticeKey]);
});

test("aliases match on the normalised article url, not on an exact string", () => {
  const detail = parseDetailResponse(noticePayload());
  const withFragment = updatesPayload(`${detail.item.source_url}#part`);
  assert.deepEqual(referenceDetailFavoriteKeys(detail, parseUpdatesResponse(withFragment)), [detail.item.id, noticeKey]);
  const keys = favoriteKeysFor(
    { kind: "collected", id: NOTICE_ID, url: "https://mp.weixin.qq.com/s/abc?chksm=1" },
    [{ kind: "reference", id: "001_SYSU_1697", url: "https://mp.weixin.qq.com/s/abc?chksm=2" }],
  );
  assert.deepEqual(keys, [noticeKey], "a different query string is a different article");
});

test("both detail pages build their favorite ids through the shared helper", () => {
  const here = fileURLToPath(new URL(".", import.meta.url));
  const pages = {
    reference: readFileSync(`${here}../app/opportunities/[id]/page.tsx`, "utf8"),
    collected: readFileSync(`${here}../app/updates/[id]/page.tsx`, "utf8"),
  };
  assert.match(pages.reference, /referenceDetailFavoriteKeys/, "the reference page must use the shared builder");
  assert.match(pages.collected, /collectedDetailFavoriteKeys/, "the collected page must use the shared builder");
  for (const [name, source] of Object.entries(pages)) {
    assert.match(source, /<FavoriteButton\b[^>]*\bids=\{favoriteKeys\}[^>]*\/>/, `${name} page must pass the whole id set`);
    assert.equal(/favoriteKeyOf/.test(source), false, `${name} page must not fall back to a single key`);
  }
});
