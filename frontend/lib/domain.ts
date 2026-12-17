// Primary categories are the eight business purposes a notice can serve. `unknown` is a
// state, not a category, and is shown as 待分类.
export const PRIMARY_CATEGORIES = ["志愿服务", "体育运动", "学科竞赛", "学术交流", "科研升学", "就业创业", "文化艺术", "校园服务"] as const;
export type PrimaryCategory = typeof PRIMARY_CATEGORIES[number] | "unknown";
export const FILTER_CATEGORIES = [...PRIMARY_CATEGORIES, "unknown"] as const;
export type FilterCategory = typeof FILTER_CATEGORIES[number];
// Legacy extraction values. They stay parseable for old payloads and old filter links.
export const CATEGORIES = ["竞赛", "科研招募", "校园活动", "学术夏令营", "学术营", "unknown"] as const;
export const TEMPORAL_STATUSES = ["expired", "open", "unknown"] as const;
export type Category = typeof CATEGORIES[number];
export type TemporalStatus = typeof TEMPORAL_STATUSES[number];
export type Filters = { q: string; category: FilterCategory | ""; category_note?: string | null; scope?:'all' };
export type SearchParams = Record<string, string | string[] | undefined>;
export type Evidence = { excerpt: string };

// Old links used the extraction vocabulary. A value that both vocabularies share maps
// directly; 学术夏令营/学术营/科研招募 all mean 科研升学; 校园活动/竞赛 are too coarse to map,
// so they fall back to all categories and the page explains why.
const LEGACY_CATEGORY: Record<string, FilterCategory> = {"学术夏令营": "科研升学", "学术营": "科研升学", "科研招募": "科研升学", "unknown": "unknown"};
// Too coarse to belong to one category; the reader is asked to choose again.
const COARSE_LEGACY = new Set(["校园活动", "竞赛"]);

export function normalizeFilters(params: SearchParams): Filters {
  const first = (value: string | string[] | undefined) => Array.isArray(value) ? value[0] ?? "" : value ?? "";
  const raw = first(params.category);
  const known = (FILTER_CATEGORIES as readonly string[]).includes(raw);
  const mapped = LEGACY_CATEGORY[raw];
  const category: FilterCategory | "" = known ? raw as FilterCategory : mapped ?? "";
  const note = raw && !known && mapped && raw !== "unknown" ? `旧分类「${raw}」已按「${mapped}」筛选。`
    : COARSE_LEGACY.has(raw) ? `旧分类「${raw}」过于笼统，已改为全部类别，请重新选择。` : null;
  return {
    q: first(params.q).trim().slice(0, 100),
    category,
    category_note: note,
    ...(first(params.scope)==='all'?{scope:'all' as const}:{}),
  };
}

export function filterQuery(filters: Filters): string {
  const query = new URLSearchParams();
  if (filters.q) query.set("q", filters.q);
  if (filters.category) query.set("category", filters.category);
  if (filters.scope==='all') query.set('scope','all');
  return query.toString();
}

export function listHref(filters: Filters): string {
  const query = filterQuery(filters);
  return query ? `/discover?${query}` : "/discover";
}

export function detailHref(id: string, filters: Filters): string {
  const query = filterQuery(filters);
  return `/opportunities/${encodeURIComponent(id)}${query ? `?${query}` : ""}`;
}

export function statusPresentation(status: TemporalStatus) {
  return {
    expired: { label: "已截止", className: "status-expired", explanation: "已知申请截止日已过，保留公告供回看。" },
    open: { label: "截止未到", className: "status-open", explanation: "已知申请截止日尚未到；是否已开放报名仍需查阅原公告。" },
    unknown: { label: "待核验", className: "status-unknown", explanation: "缺少可靠截止日，或当天的截止时刻未注明。" },
  }[status];
}

export function categoryLabel(category: string) {
  return category === "unknown" ? "待分类" : category;
}
export function primaryCategoryLabel(category: PrimaryCategory) {
  return category === "unknown" ? "待分类" : category;
}

export function isDateOnly(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const date = new Date(`${value}T00:00:00Z`);
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === value;
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return "未注明";
  if (isDateOnly(value)) {
    const [year, month, day] = value.split("-").map(Number);
    return `${year}年${month}月${day}日`;
  }
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})$/.test(value)) return "未注明";
  if (!isDateOnly(value.slice(0, 10))) return "未注明";
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return "未注明";
  const parts = new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai", year: "numeric", month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  }).formatToParts(date);
  const get = (type: string) => parts.find((part) => part.type === type)?.value ?? "";
  return `${get("year")}年${get("month")}月${get("day")}日 ${get("hour")}:${get("minute")}（北京时间）`;
}

export function formatDeadline(value: string | null | undefined): string {
  if (!value || formatDate(value) === "未注明") return "待核验";
  return isDateOnly(value) ? `${formatDate(value)} · 时刻未注明` : formatDate(value);
}

export function formatPeriod(start: string | null, end: string | null): string {
  if (!start && !end) return "未注明";
  if (start === end) return formatDate(start);
  if (!start) return `截至 ${formatDate(end)}`;
  if (!end) return `${formatDate(start)}起，结束日期未注明`;
  return `${formatDate(start)} 至 ${formatDate(end)}`;
}

export function safeSourceUrl(value: string | null | undefined): string | null {
  if (!value || /[\u0000-\u0020\u007f\\]/.test(value) || !/^https?:\/\//i.test(value)) return null;
  try {
    const url = new URL(value);
    if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) return null;
    // This is a conservative link-format policy, not a DNS/publicness check.
    // WHATWG URL already canonicalizes shortened, hex and decimal IPv4 forms.
    const host = url.hostname.toLowerCase().replace(/\.$/, "");
    if (!host || host.startsWith("[") || /^\d+\.\d+\.\d+\.\d+$/.test(host)) return null;
    const labels = host.split(".");
    if (labels.length < 2 || labels.some((label) => !/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(label))) return null;
    const localSuffixes = ["localhost", "local", "localdomain", "internal", "intranet", "lan", "home", "home.arpa", "invalid", "test", "example"];
    if (localSuffixes.some((suffix) => host === suffix || host.endsWith(`.${suffix}`))) return null;
    url.hostname = host;
    return url.href;
  } catch {
    return null;
  }
}

export function sourceHost(value: string | null | undefined): string | null {
  const safe = safeSourceUrl(value);
  return safe ? new URL(safe).hostname : null;
}

export function evidenceExcerpts(evidence: readonly Evidence[] | null | undefined): string[] {
  return [...new Set((evidence ?? []).map((item) => item.excerpt))];
}

export const DEADLINE_LABELS = {
  application_materials_submission: "申请材料提交截止",
  application_registration: "报名登记截止",
  admitted_participant_confirmation: "录取后确认截止",
  other: "其他日期",
  unknown: "日期用途待核验",
} as const;
export type DeadlineKind = keyof typeof DEADLINE_LABELS;
