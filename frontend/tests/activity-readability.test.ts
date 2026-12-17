import test from "node:test";
import assert from "node:assert/strict";
import { cleanDisplayText, fragmentsNote, groupActivityItems } from "../lib/activity-readability.ts";
import * as reports from "../lib/import-report.ts";
import { importFixture } from "./import-fixture.ts";

const evidence = (excerpt: string) => [{ source_id: "body", excerpt }];
const items = (...texts: string[]) => texts.map((text) => ({ text, evidence: evidence(text) }));
const ids = ["overview", "schedule", "eligibility", "materials", "application", "costs", "contact", "rules"];

test("a line break inside one sentence closes up instead of becoming a fragment", () => {
  const { entries } = groupActivityItems(items("考生须完成身份核验，否则", "无法通", "过核验。"));
  assert.equal(entries.length, 1);
  assert.equal(entries[0].text, "考生须完成身份核验，否则无法通过核验。");
  assert.equal(/；/.test(entries[0].text), false, "no semicolons may be inserted between fragments");
  assert.equal(entries[0].evidence.length, 3, "every fragment keeps its evidence");
});

test("a finished sentence starts a new item", () => {
  const { entries, mode } = groupActivityItems(items("报名缴费成功后，报名信息无法更改。", "若考位已满，可选择候补报名。"));
  assert.equal(mode, "reflowed");
  assert.deepEqual(entries.map((entry) => entry.text), ["报名缴费成功后，报名信息无法更改。", "若考位已满，可选择候补报名。"]);
});

test("decorative frames are removed but the heading text stays", () => {
  assert.equal(cleanDisplayText("❖ 口试准考证打印 ❖"), "口试准考证打印");
  assert.equal(cleanDisplayText("◆◆ 笔试考点"), "笔试考点");
  const { entries } = groupActivityItems(items("❖ 笔试考点 ❖", "考生应按学籍所在校区参加考试。"));
  assert.deepEqual(entries.map((entry) => entry.text), ["笔试考点", "考生应按学籍所在校区参加考试。"]);
});

test("CJK spacing noise collapses while English, URLs and numbers keep their form", () => {
  assert.equal(cleanDisplayText("居 民 身 份 证"), "居民身份证");
  assert.equal(cleanDisplayText("同 一 账 户 最 多 可 同 时 提 交"), "同一账户最多可同时提交");
  for (const kept of ["https://cet-bm.neea.edu.cn", "IE9+、360 浏览器", "3 个待兑现订单", "5 个“车次+席别”组合"]) {
    assert.equal(cleanDisplayText(kept), kept, `${kept} must survive unchanged`);
  }
  assert.equal(cleanDisplayText("https://cet-bm.neea.edu.cn"), "https://cet-bm.neea.edu.cn", "the slashes in a URL are not noise");
});

test("an existing number is kept once and never doubled", () => {
  assert.equal(cleanDisplayText("1. 登录报名系统"), "1. 登录报名系统");
  const { entries } = groupActivityItems(items("1. 登录报名系统", "（2）核对学籍信息"));
  assert.deepEqual(entries.map((entry) => entry.text), ["1. 登录报名系统", "（2）核对学籍信息"]);
  assert.equal(/\d+\.\s*\d+\./.test(entries.map((entry) => entry.text).join(" ")), false);
});

test("conditions, limits and contact addresses are never trimmed away", () => {
  const text = "仅限在校学生报名；不得重复提交，否则按无效处理；材料须在截止前提交。联系邮箱：abc@example.edu.cn";
  assert.equal(cleanDisplayText(text), text);
  const { entries } = groupActivityItems(items(text));
  assert.equal(entries[0].text, text);
});

test("a list without any sentence punctuation is reported as source lines, not as a summary", () => {
  const { entries, mode } = groupActivityItems(items("进入学生优惠资质专区", "维护、修改、查询", "本人学生优惠资质信息", "居民身份证", "港澳居民来往内地通行证"));
  assert.equal(mode, "fragments", "nothing was merged, so the display must say so");
  assert.equal(entries.length, 5);
  assert.match(fragmentsNote(entries.length) ?? "", /原文分条/);
  assert.equal(fragmentsNote(1), null, "a single item needs no note");
});

test("a bare Chinese numeral is kept: it can be a quota, an amount or a count", () => {
  const { entries } = groupActivityItems(items("名额：", "五", "人。"));
  assert.equal(entries.length, 1);
  assert.equal(entries[0].text, "名额：五人。", "the quota five must survive the display cleanup");
  assert.deepEqual(groupActivityItems(items("五")).entries.map((entry) => entry.text), ["五"]);
  assert.equal(cleanDisplayText("第 五 条"), "第五条");
});

test("full-width digits and letters keep their own word boundaries", () => {
  assert.equal(cleanDisplayText("组别：１ ２ ３"), "组别：１ ２ ３", "three numbers must not become one");
  assert.equal(cleanDisplayText("Ａ Ｂ 组"), "Ａ Ｂ 组");
  assert.equal(cleanDisplayText("１２３ 人"), "１２３ 人");
});

test("fragments from different sources never become one sentence", () => {
  const { entries } = groupActivityItems([
    { text: "仅限在校学生，", evidence: [{ source_id: "body", excerpt: "仅限在校学生，" }] },
    { text: "否则不能报名。", evidence: [{ source_id: "img-1", excerpt: "否则不能报名。" }] },
  ]);
  assert.equal(entries.length, 2, "a body line and an image line must not form one causal sentence");
  assert.equal(entries[0].text, "仅限在校学生，");
  assert.equal(entries[1].text, "否则不能报名。");
});

test("a new field label is never folded into the field above it", () => {
  const { entries } = groupActivityItems(items("报名条件：", "地点：南校园"));
  assert.deepEqual(entries.map((entry) => entry.text), ["报名条件：", "地点：南校园"]);
  const labelled = groupActivityItems(items("考生报名端网址：", "https://cet-bm.neea.edu.cn"));
  assert.deepEqual(labelled.entries.map((entry) => entry.text), ["考生报名端网址：https://cet-bm.neea.edu.cn"], "a URL is a value, not a new label");
});

test("a document list is not glued to the sentence that follows it", () => {
  const { entries } = groupActivityItems(items("台湾居民居住证等", "学生旅客可", "凭有效证件注册", "12306 账号。"));
  assert.deepEqual(entries.map((entry) => entry.text), ["台湾居民居住证等", "学生旅客可凭有效证件注册12306 账号。"]);
  assert.equal(entries.some((entry) => entry.text.includes("证等学生旅客可")), false);
});

test("the stored excerpt is never rewritten by the display cleanup", () => {
  const source = "居 民 身 份 证";
  const { entries } = groupActivityItems(items(source));
  assert.equal(entries[0].text, "居民身份证");
  assert.equal(entries[0].evidence[0].excerpt, source, "the original text stays exactly as stored");
});

function reportWith(sectionItems: string[], sectionId = "materials", keyPoints?: { text: string; evidence: { source_id: string; excerpt: string }[] }[]) {
  const base = importFixture();
  const sections = ids.map((id) => ({
    id, title: id, availability: id === sectionId ? "provided" as const : "needs_review" as const,
    items: id === sectionId ? sectionItems.map((text) => ({ text, evidence: evidence(text) })) : [],
    ...(id === sectionId && keyPoints ? { key_points: keyPoints } : {}),
  }));
  return reports.parseImportReport({
    ...base,
    body: { ...base.body, text: sectionItems.join("\n") },
    resources: [],
    activity: { status: "ready", title: "公开活动", summary: "公开活动的信息整理", method: "deepseek", warnings: [], sections },
  });
}

test("the report view shows complete matters instead of one semicolon-joined paragraph", () => {
  const view = reports.activityPresentation(reportWith(["考生应严格按照系统登记的", "学籍信息登录报名系统，", "并核对学院、专业、照片", "和校区等。", "信息确认后无法更改。"]));
  const materials = view.sections[3];
  assert.deepEqual(materials.keyPoints.map((point) => point.text), [
    "考生应严格按照系统登记的学籍信息登录报名系统，并核对学院、专业、照片和校区等。",
    "信息确认后无法更改。",
  ]);
  assert.equal(/；/.test(materials.keyPoints.map((point) => point.text).join("")), false, "no semicolons are inserted between fragments");
  assert.equal(materials.keyPointsNote, null, "a reflowed section needs no source-line note");
});

test("a section without a validated summary keeps several matters and says they are source lines", () => {
  const view = reports.activityPresentation(reportWith(["居民身份证", "港澳居民来往内地通行证", "台湾居民来往大陆通行证", "学生证"]));
  const materials = view.sections[3];
  assert.deepEqual(materials.keyPoints.map((point) => point.text), ["居民身份证", "港澳居民来往内地通行证", "台湾居民来往大陆通行证", "学生证"]);
  assert.match(materials.keyPointsNote ?? "", /原文分条/);
});

test("a validated summary is still shown as written", () => {
  const view = reports.activityPresentation(reportWith(["考生应严格按照系统登记的", "学籍信息登录报名系统。"], "materials", [
    { text: "考生须按学籍信息登录系统核对信息，确认后无法更改。", evidence: evidence("考生应严格按照系统登记的") },
  ]));
  const materials = view.sections[3];
  assert.deepEqual(materials.keyPoints.map((point) => point.text), ["考生须按学籍信息登录系统核对信息，确认后无法更改。"]);
  assert.equal(materials.keyPointsNote, null);
});
