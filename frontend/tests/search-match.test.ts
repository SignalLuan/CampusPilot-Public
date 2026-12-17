import test from "node:test";
import assert from "node:assert/strict";
import { fromOpportunity, matchesFilters } from "../lib/discovery.ts";
import type { Opportunity } from "../lib/types.ts";
import { searchMatch } from "../lib/search-match.ts";

const cases: [string, string, number][] = [
  ["比赛", "全国大学生比赛通知", 2],
  [" 比赛 ", "摄影竞赛报名", 1],
  ["比赛", "创新创业大赛", 1],
  ["大赛", "摄影比赛", 1],
  ["竞赛", "摄影比赛", 1],
  ["摄影比赛", "摄影大赛报名", 1],
  ["摄影比赛", "摄影讲座与英语大赛", 0],
  ["篮球比赛", "摄影竞赛报名", 0],
  ["比赛 报名", "报名参加摄影大赛", 1],
  ["比赛 报名", "摄影竞赛获奖名单", 0],
  ["比赛 报名", "报名参加摄影比赛", 2],
  ["比赛", "竞赛与比赛通知", 2],
  ["讲座", "学院学术报告预告", 1],
  ["学术报告", "学院讲座预告", 1],
  ["招聘会", "毕业生双选会", 1],
  ["志愿服务", "周末志愿活动报名", 1],
  ["志愿者", "校园义工招募", 1],
  ["交换生", "交流生项目申请", 1],
  ["比赛", "竞赛报名及摄影大赛", 1],
  ["比赛", "赛场维修公告", 0],
  ["奖学金", "助学金申请通知", 0],
  ["报名", "申请材料说明", 0],
  ["ＡＩ比赛", "ai竞赛报名", 1],
  ["ＲＯＢＯＴ", "Robot 比赛", 2],
  ["C++比赛", "C++竞赛报名", 1],
  ["C++比赛", "CCCC竞赛报名", 0],
  ["摄影(比赛)", "摄影(大赛)", 1],
  ["摄影(比赛)", "摄影大赛", 0],
  ["竞.*", "竞赛报名", 0],
  ["不存在", "摄影竞赛", 0],
  ["", "任何公告", 2],
  ["比赛", "", 0],
];

for (const [query, text, expected] of cases) {
  test(`search match ${JSON.stringify(query)} / ${JSON.stringify(text)} -> ${expected}`, () => {
    assert.equal(searchMatch(query, text), expected);
  });
}

test("discovery finds competition wording while preserving category filtering", () => {
  const item = fromOpportunity({
    id: "synthetic-search", title: "大学生摄影大赛报名", publisher: "合成学院",
    primary_category: "学科竞赛", category: "竞赛", published_date: "2026-12-01",
    source_url: "https://example.edu.cn/search", location: null,
    application_deadline: null, event_start_date: null, event_end_date: null,
    temporal_status: "unknown", annotation_status: "reference_reviewed",
    model_tested: false, manual_review_required: true, content_summary: null,
  } satisfies Opportunity);
  assert.equal(matchesFilters(item, { q: "摄影比赛", category: "" }), true);
  assert.equal(matchesFilters(item, { q: "摄影比赛", category: "校园服务" }), false);
  assert.equal(matchesFilters(item, { q: "篮球比赛", category: "" }), false);
});
