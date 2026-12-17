import test from "node:test";
import assert from "node:assert/strict";
import {
  articleIdentity, favoriteKeyOf, fromCollected, fromOpportunity, kindOfFavoriteKey,
  fieldDisplay, matchesFilters, mergeDiscovery, noticeIdOfFavoriteKey, publishedDateLabel, sortByPublishedDate, splitFavorites,
} from "../lib/discovery.ts";
import {readFavorites, toggleArticleFavorite, toggleFavorite} from "../lib/favorites.ts";
import type { CollectedNotice, Opportunity } from "../lib/types.ts";
import type { PrimaryCategory } from "../lib/domain.ts";

// Synthetic fixtures only: never loaded by the application.
function sample(id: string, published: string | null, over: Partial<Opportunity> = {}): Opportunity {
  return {
    id, title: `参考样本 ${id}`, category: "校园活动", publisher: "教务处", location: "东校园",
    published_date: published, application_deadline: null, event_start_date: null, event_end_date: null,
    temporal_status: "unknown", source_url: `https://www.sysu.edu.cn/news/${id}.htm`,
    annotation_status: "reference_reviewed", primary_category: "学科竞赛", model_tested: false, manual_review_required: true,
    content_summary: null, ...over,
  };
}

function notice(id: string, published: string | null, over: Partial<CollectedNotice> = {}): CollectedNotice {
  return {
    id, url: `https://mp.weixin.qq.com/s/${id}`, title: `采集公告 ${id}`, publisher: "教务部",
    published_date: published, status: "validated", revision: 1, first_seen: "2026-11-26T08:00:00+00:00",
    updated_at: "2026-11-26T09:00:00+00:00", core_passed: true, report_id: "a".repeat(32),
    processing_reason: null, queue_position: null, schedule_preview: [], human_review_status: "pending",
    coverage: "web_body_only", primary_category: "校园服务", location: null, unread_resources: [], deadlines: [], event_period: null, ...over,
  };
}

test('text-only source collection does not claim a queued AI report',()=>{
  const item=fromCollected(notice('f'.repeat(32),null,{status:'queued',core_passed:false,report_id:null,processing_reason:'source_text_only'}));
  assert.match(item.status_label,/原文已采集/);assert.doesNotMatch(item.status_label,/已进入.*队列/);
});

test("the same article from both sources becomes one card and keeps its collected entry point", () => {
  const shared = "https://www.sysu.edu.cn/news/shared.htm";
  const reference = [sample("shared", "2026-11-20", {source_url: shared})];
  const collected = [notice("b".repeat(32), "2026-11-20", {url: shared})];
  const merged = mergeDiscovery(reference, collected);
  assert.equal(merged.length, 1);
  assert.equal(merged[0].kind, "reference");
  assert.ok(merged[0].also_collected?.startsWith("/updates/"));
});

test("different articles stay separate even with the same title, and WeChat parameters keep their identity", () => {
  const a = notice("c".repeat(32), "2026-11-20", {title: "同一个标题", url: "https://mp.weixin.qq.com/s/abc?chksm=1"});
  const b = notice("d".repeat(32), "2026-11-20", {title: "同一个标题", url: "https://mp.weixin.qq.com/s/abc?chksm=2"});
  const merged = mergeDiscovery([], [a, b]);
  assert.equal(merged.length, 2, "a different query string is a different article");
  assert.notEqual(articleIdentity(a.url), articleIdentity(b.url));
  assert.equal(articleIdentity("https://mp.weixin.qq.com/s/abc?chksm=1#part"), articleIdentity("https://mp.weixin.qq.com/s/abc/?chksm=1"));
});

test("the list is ordered by published date, unknown dates last, ties deterministic", () => {
  const items = mergeDiscovery(
    [sample("old", "2025-12-31"), sample("new", "2026-01-01")],
    [notice("e".repeat(32), "2026-11-20"), notice("f".repeat(32), null), notice("g".repeat(32), "2026-13-45"), notice("h".repeat(32), "2026-11-20")],
  );
  const ordered = sortByPublishedDate(items);
  assert.deepEqual(ordered.slice(0, 3).map((item) => item.id), ["e".repeat(32), "h".repeat(32), "new"]);
  assert.deepEqual(ordered.slice(3).map((item) => item.id), ["old", "f".repeat(32), "g".repeat(32)]);
  assert.deepEqual(sortByPublishedDate(items).map((item) => item.key), ordered.map((item) => item.key), "same-day order is stable");
  assert.equal(publishedDateLabel("2026-13-45"), "发布日期未知");
});

test("a collected card never borrows the activity time as its application deadline", () => {
  const card = fromCollected(notice("i".repeat(32), "2026-11-20", {schedule_preview: ["11月2日 15:00-16:30", "东校园A206"]}));
  assert.equal(card.deadline, null);
  assert.equal(card.location, null, "an unknown location stays unknown");
  assert.match(card.schedule ?? "", /11月2日/);
});

test("a collected deadline is taken from the application kinds only", () => {
  const card = fromCollected(notice("j".repeat(32), "2026-11-20", {deadlines: [
    {kind: "application_registration", raw_text: "十一月一日 晚上十点", date: null, normalized_at: null, timezone: null, timezone_basis: "unknown", applies_to: null, evidence: []},
    {kind: "other", raw_text: "11月2日", date: null, normalized_at: null, timezone: null, timezone_basis: "unknown", applies_to: null, evidence: []},
  ]}));
  assert.equal(card.deadline, "十一月一日 晚上十点");
});

test("favorite identity uses the notice id, not the report id", () => {
  const first = fromCollected(notice("k".repeat(32), "2026-11-20", {report_id: "1".repeat(32)}));
  const retried = fromCollected(notice("k".repeat(32), "2026-11-20", {report_id: "2".repeat(32)}));
  assert.equal(first.key, retried.key);
  assert.equal(first.key, favoriteKeyOf({kind: "collected", id: "k".repeat(32)}));
  assert.equal(kindOfFavoriteKey(first.key), "collected");
  assert.equal(noticeIdOfFavoriteKey(first.key), "k".repeat(32));
  assert.equal(kindOfFavoriteKey(fromOpportunity(sample("001_SYSU_1697", null)).key), "reference");
});

test("version 1 favorites stay readable next to the new collected keys", () => {
  let raw: string | null = JSON.stringify({version: 1, ids: ["001_SYSU_1697"]});
  const store = {getItem: () => raw, setItem: (_key: string, next: string) => { raw = next; }};
  assert.deepEqual(readFavorites(store).ids, ["001_SYSU_1697"]);
  const key = favoriteKeyOf({kind: "collected", id: "l".repeat(32)});
  assert.deepEqual(toggleFavorite(store, key).ids, ["001_SYSU_1697", key], "the old favorite is not dropped");
  assert.deepEqual(toggleFavorite(store, key).ids, ["001_SYSU_1697"]);
});

test("both sources are filtered by the same primary category", () => {
  const reference = sample("001_SYSU_1697", "2026-11-20", {primary_category: "科研升学"});
  const collected = notice("m".repeat(32), "2026-11-21", {primary_category: "校园服务"});
  const cards = mergeDiscovery([reference], [collected]);
  const found = (filter: {q: string; category: string}) =>
    cards.filter((item) => matchesFilters(item, filter, item.kind === "reference" ? reference : undefined)).map((item) => item.kind);
  assert.deepEqual(found({q: "", category: ""}), ["reference", "collected"]);
  assert.deepEqual(found({q: "", category: "科研升学"}), ["reference"]);
  assert.deepEqual(found({q: "", category: "校园服务"}), ["collected"], "a collected notice must be findable by category");
  assert.deepEqual(found({q: "", category: "体育运动"}), []);
  assert.deepEqual(found({q: "采集公告", category: ""}), ["collected"]);
  assert.deepEqual(found({q: "教务", category: ""}), ["reference", "collected"]);
});

test("a volunteer post for a ball game is only filtered as volunteering", () => {
  const volunteer = fromCollected(notice("v".repeat(32), "2026-11-20", {title: "篮球赛志愿者招募", primary_category: "志愿服务"}));
  const sport = fromCollected(notice("w".repeat(32), "2026-11-20", {title: "篮球赛参赛报名", primary_category: "体育运动"}));
  const cards = [volunteer, sport];
  const found = (category: string) => cards.filter((item) => matchesFilters(item, {q: "", category}, undefined)).map((item) => item.title);
  assert.deepEqual(found("志愿服务"), ["篮球赛志愿者招募"]);
  assert.deepEqual(found("体育运动"), ["篮球赛参赛报名"]);
});

test("a merged card keeps one category, and an unclear pair stays unknown", () => {
  const shared = "https://www.sysu.edu.cn/news/shared.htm";
  const same = mergeDiscovery([sample("shared", "2026-11-20", {source_url: shared, primary_category: "科研升学"})],
    [notice("x".repeat(32), "2026-11-20", {url: shared, primary_category: "科研升学"})]);
  assert.equal(same.length, 1);
  assert.equal(same[0].primary_category, "科研升学");
  const oneKnown = mergeDiscovery([sample("shared", "2026-11-20", {source_url: shared, primary_category: "unknown"})],
    [notice("y".repeat(32), "2026-11-20", {url: shared, primary_category: "学术交流"})]);
  assert.equal(oneKnown[0].primary_category, "学术交流", "a known value wins over 待分类");
  const conflict = mergeDiscovery([sample("shared", "2026-11-20", {source_url: shared, primary_category: "文化艺术"})],
    [notice("z".repeat(32), "2026-11-20", {url: shared, primary_category: "体育运动"})]);
  assert.equal(conflict[0].primary_category, "unknown", "two different known values stay 待分类");
});

test("a category conflict between aliases survives the duplicates that follow it", () => {
  const shared = "https://www.sysu.edu.cn/news/conflict.htm";
  const ids = ["1", "2", "3"].map((digit) => digit.repeat(32));
  // The reference card holds the first record; every later record is a collected copy of
  // the same article, so all of them collapse into that one card.
  const run = (categories: PrimaryCategory[]) => mergeDiscovery(
    [sample("conflict", "2026-11-20", {source_url: shared, primary_category: categories[0]})],
    categories.slice(1).map((category, index) => notice(ids[index], "2026-11-20", {url: shared, primary_category: category})),
  );
  const filter = (category: string) => ({q: "", category});

  for (const categories of [
    ["文化艺术", "体育运动", "体育运动"],
    ["文化艺术", "体育运动", "文化艺术"],
    ["体育运动", "文化艺术", "文化艺术"],
    ["文化艺术", "体育运动", "学术交流"],
    ["unknown", "文化艺术", "体育运动"],
    ["文化艺术", "体育运动", "unknown"],
  ] as PrimaryCategory[][]) {
    const merged = run(categories);
    assert.equal(merged.length, 1, `${categories.join("/")} is one article`);
    assert.equal(merged[0].primary_category, "unknown", `${categories.join("/")} cannot claim one category`);
    assert.equal(merged[0].category_conflict, true, `${categories.join("/")} records why it is 待分类`);
    for (const category of ["文化艺术", "体育运动", "学术交流"]) {
      assert.equal(matchesFilters(merged[0], filter(category), undefined), false, `${categories.join("/")} must not match ${category}`);
    }
    assert.equal(matchesFilters(merged[0], filter("unknown"), undefined), true, "it is still reachable as 待分类");
    // Every alias stays usable, so a favorite saved from any copy still finds the card.
    assert.deepEqual(merged[0].favorite_keys,
      ["conflict", ...ids.slice(0, categories.length - 1).map((id) => favoriteKeyOf({kind: "collected", id}))]);
    for (const key of merged[0].favorite_keys) {
      assert.deepEqual(splitFavorites(merged, [key]).shown.map((item) => item.key), ["conflict"], `${key} still resolves`);
    }
  }
});

test("one known category among unknown copies is still used", () => {
  const shared = "https://www.sysu.edu.cn/news/agree.htm";
  const known = mergeDiscovery(
    [sample("agree", "2026-11-20", {source_url: shared, primary_category: "unknown"})],
    [notice("4".repeat(32), "2026-11-20", {url: shared, primary_category: "学术交流"}),
     notice("5".repeat(32), "2026-11-20", {url: shared, primary_category: "unknown"})],
  );
  assert.equal(known[0].primary_category, "学术交流", "an unknown copy never erases a known one");
  assert.equal(known[0].category_conflict, false);
  const same = mergeDiscovery(
    [sample("agree", "2026-11-20", {source_url: shared, primary_category: "文化艺术"})],
    [notice("6".repeat(32), "2026-11-20", {url: shared, primary_category: "文化艺术"})],
  );
  assert.equal(same[0].primary_category, "文化艺术");
  assert.equal(same[0].category_conflict, false, "agreement is not a conflict");
});

test("a field that is not known yet is never reported as missing from the source", () => {
  const queued = fromCollected(notice("n".repeat(32), "2026-11-20", {status: "queued", core_passed: false}));
  const failed = fromCollected(notice("o".repeat(32), "2026-11-20", {status: "failed"}));
  const interrupted = fromCollected(notice("p".repeat(32), "2026-11-20", {status: "interrupted", core_passed: false}));
  const ready = fromCollected(notice("q".repeat(32), "2026-11-20", {status: "validated"}));
  const reference = fromOpportunity(sample("001_SYSU_1697", "2026-11-20"));
  for (const card of [queued, failed, interrupted, ready, reference]) {
    const text = Object.values(fieldDisplay(card)).join(" ");
    assert.equal(/来源未提供/.test(text), false, `${card.id} must not claim the source never provided a field`);
    assert.equal(/已读取网页正文/.test(text) && card.certainty !== "confirmed", false, `${card.id} must not claim the body was read`);
  }
  assert.equal(fieldDisplay(queued).deadline, "整理中，尚未确认");
  assert.equal(fieldDisplay(queued).location, "整理中，尚未确认");
  assert.equal(fieldDisplay(failed).location, "整理未完成，尚未确认");
  assert.equal(fieldDisplay(interrupted).deadline, "整理未完成，尚未确认");
  assert.equal(fieldDisplay(fromOpportunity(sample("001_SYSU_1697", "2026-11-20", {location: null}))).location, "待核对原文");
  assert.equal(fieldDisplay(queued).bodyNote, "正在读取正文与资源");
  assert.equal(fieldDisplay(failed).bodyNote, "整理未完成，正文与资源状态待核对");
  assert.equal(fieldDisplay(ready).bodyNote, "已读取网页正文 · 尚未人工复核");
  assert.equal(fieldDisplay(fromCollected(notice("r".repeat(32), "2026-11-20", {schedule_preview: ["广州举行"]}))).schedule, "广州举行", "a known value is still shown");
  assert.equal(fieldDisplay(fromCollected(notice("s".repeat(32), "2026-11-20", {status: "validated", unread_resources: [{url: null}, {url: null}]}))).bodyNote, "2 项媒体或附件尚未核读");
});

test("a reference sample without coverage evidence stays unspecified instead of claiming absence", () => {
  const bare = fieldDisplay(fromOpportunity(sample("001_SYSU_1697", "2026-11-20", {location: null})));
  assert.deepEqual([bare.deadline, bare.schedule, bare.location], ["待核对原文", "待核对原文", "待核对原文"]);
  const known = fromOpportunity(sample("002_SYSU_DRAWING_136", "2025-10-21", {
    content_summary: {location: "东校园", schedule: "11月29日 8:00—12:00", capacity: "20人"},
  }));
  assert.equal(fieldDisplay(known).location, "东校园");
  assert.equal(fieldDisplay(known).schedule, "11月29日 8:00—12:00");
  assert.equal(fieldDisplay(known).deadline, "待核对原文");
});

test("one article reachable from two sources keeps both favorite keys alive", () => {
  const shared = "https://www.sysu.edu.cn/news/shared.htm";
  const reference = sample("shared", "2026-11-20", {source_url: shared});
  const collectedKey = favoriteKeyOf({kind: "collected", id: "t".repeat(32)});
  const cards = mergeDiscovery([reference], [notice("t".repeat(32), "2026-11-20", {url: shared})]);
  assert.equal(cards.length, 1);
  assert.deepEqual(cards[0].favorite_keys, ["shared", collectedKey]);

  let raw: string | null = null;
  const store = {getItem: () => raw, setItem: (_key: string, next: string) => { raw = next; }};
  // Saving from the merged card writes every id, so both detail pages agree.
  assert.deepEqual(toggleArticleFavorite(store, cards[0].favorite_keys).ids, ["shared", collectedKey]);
  assert.deepEqual(readFavorites(store).ids, ["shared", collectedKey], "a refresh keeps both ids");
  assert.deepEqual(splitFavorites(cards, readFavorites(store).ids), {shown: cards, missing: []});
  // Cancelling removes this article's ids only.
  toggleArticleFavorite(store, ["001_SYSU_1697"]);
  assert.deepEqual(toggleArticleFavorite(store, cards[0].favorite_keys).ids, ["001_SYSU_1697"]);
  assert.deepEqual(splitFavorites(cards, readFavorites(store).ids).shown.map((item) => item.key), []);
});

test("an older favorite saved only from the collected side still resolves to the single card", () => {
  const shared = "https://www.sysu.edu.cn/news/shared.htm";
  const collectedKey = favoriteKeyOf({kind: "collected", id: "u".repeat(32)});
  const cards = mergeDiscovery([sample("shared", "2026-11-20", {source_url: shared})], [notice("u".repeat(32), "2026-11-20", {url: shared})]);
  const split = splitFavorites(cards, [collectedKey]);
  assert.deepEqual(split.shown.map((item) => item.key), ["shared"], "the card is saved through its alias");
  assert.deepEqual(split.missing, [], "it is not reported as missing");
  let raw: string | null = JSON.stringify({version: 1, ids: [collectedKey]});
  const store = {getItem: () => raw, setItem: (_key: string, next: string) => { raw = next; }};
  assert.deepEqual(toggleArticleFavorite(store, cards[0].favorite_keys).ids, [], "cancelling clears only the alias that existed");
});
