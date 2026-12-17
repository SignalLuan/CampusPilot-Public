import assert from "node:assert/strict";
import test from "node:test";
import { evidenceExcerpts, formatDate, formatDeadline, normalizeFilters, safeSourceUrl, statusPresentation } from "../lib/domain.ts";

test("keeps unknown and open statuses distinct without claiming registration is open", () => {
  assert.equal(statusPresentation("unknown").label, "待核验");
  assert.equal(statusPresentation("open").label, "截止未到");
  assert.equal(statusPresentation("expired").label, "已截止");
});

test("preserves date-only precision and converts explicit timestamps to Beijing time", () => {
  assert.equal(formatDate("2026-06-29"), "2026年6月29日");
  assert.equal(formatDeadline("2026-06-29"), "2026年6月29日 · 时刻未注明");
  assert.equal(formatDeadline("2026-06-29T04:00:00Z"), "2026年6月29日 12:00（北京时间）");
  assert.equal(formatDeadline(null), "待核验");
  assert.equal(formatDate("2026-02-30"), "未注明");
  assert.equal(formatDate("2026-06-29T12:00:00"), "未注明");
});

test("filters source link syntax, credentials, protocols and control characters", () => {
  assert.equal(safeSourceUrl("https://sges.sysu.edu.cn/article/1697"), "https://sges.sysu.edu.cn/article/1697");
  for (const value of [null, "", "javascript:alert(1)", "data:text/html,hello", "file:///C:/secret", "//evil.example", "https://user:pass@example.com", "https://example.com\n/path", "https:\\evil.example", "http://127.0.0.1:8000/private", "http://localhost/private", "http://[::1]/private"]) {
    assert.equal(safeSourceUrl(value), null, String(value));
  }
});

const restrictedSourceHosts = [
  "localhost.", "LOCALHOST.", "intranet", "campus.internal", "desk.local.", "portal.localhost.",
  "node.localdomain", "institution.lan", "institution.home.arpa", "100.64.0.1", "198.18.0.1", "8.8.8.8",
  "10.0.0.1", "192.168.1.2", "172.16.0.1", "169.254.1.2", "127.1", "0x7f000001", "2130706433",
  "[::1]", "[::ffff:127.0.0.1]", "[fc00::1]", "[fe80::1]", "[2001:4860:4860::8888]",
];
for (const host of restrictedSourceHosts) {
  test(`rejects restricted or literal source destination ${host}`, () => {
    assert.equal(safeSourceUrl(`http://${host}/notice`), null);
  });
}

test("normalizes domain case and a DNS trailing dot while retaining normal announcement and form domains", () => {
  assert.equal(safeSourceUrl("HTTPS://SGES.SYSU.EDU.CN./article/1697"), "https://sges.sysu.edu.cn/article/1697");
  assert.equal(safeSourceUrl("https://forms.qq.com/example"), "https://forms.qq.com/example");
  assert.equal(safeSourceUrl("https://www.wjx.cn/vm/example.aspx"), "https://www.wjx.cn/vm/example.aspx");
});

test("normalizes only supported filters, caps keyword length, and avoids duplicate parameter ambiguity", () => {
  // A shared value passes through; an old extraction value maps to its new category.
  assert.deepEqual(normalizeFilters({q: [" 地理 & 科研 ", "ignored"], category: "志愿服务", temporal_status: "expired"}), {q: "地理 & 科研", category: "志愿服务", category_note: null});
  assert.deepEqual(normalizeFilters({q: "", category: "学术夏令营", temporal_status: ""}), {q: "", category: "科研升学", category_note: "旧分类「学术夏令营」已按「科研升学」筛选。"});
  // 校园活动 and 竞赛 are too coarse to map, so the reader is told to pick again.
  assert.deepEqual(normalizeFilters({q: "", category: "校园活动", temporal_status: ""}), {q: "", category: "", category_note: "旧分类「校园活动」过于笼统，已改为全部类别，请重新选择。"});
  assert.deepEqual(normalizeFilters({q: "a".repeat(101), category: "unsupported", temporal_status: "报名中"}), {q: "a".repeat(100), category: "", category_note: null});
  assert.deepEqual(normalizeFilters({q: "", category: "unknown", temporal_status: ""}), {q: "", category: "unknown", category_note: null}, "an old unknown link still means 待分类");
});

test("evidence remains literal, complete and deduplicated, with null-safe empty handling", () => {
  assert.deepEqual(evidenceExcerpts(null), []);
  assert.deepEqual(evidenceExcerpts([{excerpt:"<script>literal text</script>"}, {excerpt:"<script>literal text</script>"}, {excerpt:"完整的第二段\n包括换行"}]), ["<script>literal text</script>", "完整的第二段\n包括换行"]);
});
