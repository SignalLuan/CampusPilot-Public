import type { CollectedNotice, Opportunity } from "./types.ts";
import { isDateOnly, sourceHost, type PrimaryCategory } from "./domain.ts";
import { noticeOverview } from "./notice-presentation.ts";
import { searchMatch } from "./search-match.ts";

/**
 * One card model for both notice sources.
 *
 * The two backends keep their own semantics: a reference sample is a reviewed public
 * sample, a collected notice is an automatically read article. Nothing here upgrades a
 * collected notice into a reviewed sample or invent a category, location or deadline.
 */
export type DiscoveryKind = "reference" | "collected" | "imported";
export type DiscoveryTone = "reference" | "ready" | "pending" | "failed";
/** How much is actually known about a card's fields. */
export type Certainty = "confirmed" | "pending" | "failed";

export type DiscoveryItem = {
  key: string;
  kind: DiscoveryKind;
  id: string;
  title: string;
  publisher: string | null;
  published_date: string | null;
  source_url: string;
  href: string;
  status_label: string;
  tone: DiscoveryTone;
  /** The single business category both sources are filtered by. */
  primary_category: PrimaryCategory;
  /**
   * True when two sources named different known categories for this one article. The card
   * then shows 待分类 for a known reason, and later duplicates cannot undo that.
   */
  category_conflict: boolean;
  certainty: Certainty;
  deadline: string | null;
  schedule: string | null;
  location: string | null;
  unread: number;
  /** Every favorite identity this article answers to; the first one is canonical. */
  favorite_keys: string[];
  /** A second source for the same article, kept as an extra entry point. */
  also_collected: string | null;
};

const NOTICE_PREFIX = "notice-";

/** Stable favorite identity. Collected notices use the notice id, never a report id. */
export function favoriteKeyOf(item: { kind: DiscoveryKind; id: string }): string {
  return item.kind === "collected" ? `${NOTICE_PREFIX}${item.id}` : item.kind === "imported" ? `imported-${item.id}` : item.id;
}

export function kindOfFavoriteKey(key: string): DiscoveryKind {
  return key.startsWith(NOTICE_PREFIX) ? "collected" : /^imported-[a-f0-9]{32}$/.test(key) ? "imported" : "reference";
}

export function noticeIdOfFavoriteKey(key: string): string | null {
  return key.startsWith(NOTICE_PREFIX) ? key.slice(NOTICE_PREFIX.length) : null;
}

/**
 * Article identity for de-duplication.
 *
 * Only the parts that cannot change the article are normalised: fragment, trailing slash
 * and host case. Every query parameter is kept, because WeChat identity lives in them.
 */
export function articleIdentity(value: string): string | null {
  try {
    const url = new URL(value);
    if (url.protocol !== "https:" && url.protocol !== "http:") return null;
    const path = url.pathname.replace(/\/+$/, "");
    return `${url.host.toLowerCase()}${path}${url.search}`;
  } catch {
    return null;
  }
}

const APPLICATION_KINDS = new Set(["application_registration", "application_materials_submission"]);

function collectedDeadline(item: CollectedNotice): string | null {
  const found = item.deadlines.filter((deadline) => APPLICATION_KINDS.has(deadline.kind));
  const raw = found.map((deadline) => deadline.raw_text.trim()).filter(Boolean);
  return raw.length ? raw.join("；") : null;
}

function collectedSchedule(item: CollectedNotice): string | null {
  const lines = item.schedule_preview.map((line) => line.trim()).filter(Boolean);
  return lines.length ? lines.join(" / ") : null;
}

const COLLECTED_STATUS: Record<CollectedNotice["status"], { label: string; tone: DiscoveryTone; certainty: Certainty }> = {
  queued: { label: "已进入整理队列", tone: "pending", certainty: "pending" },
  extracting: { label: "正在读取与整理", tone: "pending", certainty: "pending" },
  validated: { label: "AI 整理待核验", tone: "ready", certainty: "confirmed" },
  needs_review: { label: "整理结果需要核对", tone: "pending", certainty: "confirmed" },
  failed: { label: "AI 整理未完成", tone: "failed", certainty: "failed" },
  interrupted: { label: "整理中断 · 原文已保存", tone: "failed", certainty: "failed" },
};

export function fromOpportunity(item: Opportunity): DiscoveryItem {
  // Reference samples keep the formatting the sample card already used, so a known
  // timestamp is still shown as a readable deadline rather than raw ISO text.
  const overview = noticeOverview(item);
  return {
    key: favoriteKeyOf({ kind: "reference", id: item.id }),
    kind: "reference",
    id: item.id,
    title: item.title,
    publisher: item.publisher,
    published_date: item.published_date,
    source_url: item.source_url,
    href: `/opportunities/${encodeURIComponent(item.id)}`,
    status_label: "参考样本 · 待团队复核",
    tone: "reference",
    primary_category: item.primary_category,
    category_conflict: false,
    certainty: "confirmed",
    deadline: overview.deadline,
    schedule: overview.schedule,
    location: overview.location,
    unread: 0,
    favorite_keys: [favoriteKeyOf({ kind: "reference", id: item.id })],
    also_collected: null,
  };
}

export function fromCollected(item: CollectedNotice): DiscoveryItem {
  const status = COLLECTED_STATUS[item.status];
  return {
    key: favoriteKeyOf({ kind: "collected", id: item.id }),
    kind: "collected",
    id: item.id,
    title: item.title,
    publisher: item.publisher,
    published_date: item.published_date,
    source_url: item.url,
    href: `/updates/${item.id}`,
    status_label: item.processing_reason==='historical_backfill_text_only'?'历史补读 · 原文可读':item.processing_reason==='source_text_only'?'原文已采集 · AI 报告尚未安排':status.label,
    tone: status.tone,
    primary_category: item.primary_category,
    category_conflict: false,
    certainty: status.certainty,
    deadline: collectedDeadline(item),
    schedule: collectedSchedule(item),
    location: item.location,
    unread: item.unread_resources.length,
    favorite_keys: [favoriteKeyOf({ kind: "collected", id: item.id })],
    also_collected: null,
  };
}

type CategoryState = Pick<DiscoveryItem, "primary_category" | "category_conflict">;

/**
 * One card, one category.
 *
 * A single known value wins over 待分类, because one source simply saved less text. Two
 * different known values cannot both be true, so they become 待分类 and the conflict is
 * recorded. That record is sticky: without it, a third duplicate would quietly restore a
 * definite category and the answer would depend on which copy was merged last.
 */
function mergeCategory(left: CategoryState, right: CategoryState): CategoryState {
  if (left.category_conflict || right.category_conflict) {
    return { primary_category: "unknown", category_conflict: true };
  }
  if (left.primary_category === right.primary_category) return left;
  if (left.primary_category === "unknown") return right;
  if (right.primary_category === "unknown") return left;
  return { primary_category: "unknown", category_conflict: true };
}

/**
 * Merge both sources into one list.
 *
 * Identical articles collapse to a single card. The reference sample wins the card because
 * it carries the reviewed annotation; the collected record stays reachable through
 * `also_collected`. Matching is by article identity only, never by title similarity.
 */
export function mergeDiscovery(reference: Opportunity[], collected: CollectedNotice[]): DiscoveryItem[] {
  const merged: DiscoveryItem[] = [];
  const byIdentity = new Map<string, DiscoveryItem>();

  for (const item of reference) {
    const card = fromOpportunity(item);
    merged.push(card);
    const identity = articleIdentity(item.source_url);
    if (identity && !byIdentity.has(identity)) byIdentity.set(identity, card);
  }
  for (const item of collected) {
    const identity = articleIdentity(item.url);
    const existing = identity ? byIdentity.get(identity) : undefined;
    const card = fromCollected(item);
    if (existing) {
      existing.also_collected = `/updates/${item.id}`;
      // The collected record keeps its own favorite identity, so a favorite saved from
      // either detail page still resolves to this one card.
      const key = favoriteKeyOf({ kind: "collected", id: item.id });
      if (!existing.favorite_keys.includes(key)) existing.favorite_keys.push(key);
      // One card, one category. A known value wins over 待分类; two different known values
      // stay 待分类 and that conflict outlives every later alias.
      const state = mergeCategory(existing, card);
      existing.primary_category = state.primary_category;
      existing.category_conflict = state.category_conflict;
      continue;
    }
    merged.push(card);
    if (identity && !byIdentity.has(identity)) byIdentity.set(identity, card);
  }
  return merged;
}

/** Published date descending; unknown or invalid dates last; deterministic ties. */
export function sortByPublishedDate(items: DiscoveryItem[]): DiscoveryItem[] {
  const dated = items.filter((item) => item.published_date !== null && isDateOnly(item.published_date));
  const undated = items.filter((item) => item.published_date === null || !isDateOnly(item.published_date));
  const byKey = (a: DiscoveryItem, b: DiscoveryItem) => a.key < b.key ? -1 : a.key > b.key ? 1 : 0;
  const newestFirst = [...dated].sort((a, b) => {
    if (a.published_date !== b.published_date) return a.published_date! < b.published_date! ? 1 : -1;
    return byKey(a, b);
  });
  return [...newestFirst, ...[...undated].sort(byKey)];
}

export function publishedDateLabel(value: string | null): string {
  return value !== null && isDateOnly(value) ? value : "发布日期未知";
}

export type DiscoveryFilters = { q: string; category: string };

/**
 * Search and category filtering apply to reference, collected and imported articles.
 * Deadline status is display information and never a filter.
 */
export function matchesFilters(item: DiscoveryItem, filters: DiscoveryFilters, _reference?: Opportunity): boolean {
  if (!searchMatch(filters.q, `${item.title} ${item.publisher ?? ""}`)) return false;
  // Both sources are filtered by the same primary category; a collected notice is no
  // longer hidden just because it has no reviewed reference record.
  if (filters.category && item.primary_category !== filters.category) return false;
  return true;
}

const PENDING_TEXT: Record<Certainty, string> = {
  confirmed: "待核对原文",
  pending: "整理中，尚未确认",
  failed: "整理未完成，尚未确认",
};

/**
 * Display text for fields that may simply not be known yet.
 *
 * A null field on a queued, finished-with-failure or unread article only means it has not
 * been confirmed, so it is never reported as "the source does not provide it".
 */
export function fieldDisplay(item: DiscoveryItem): { deadline: string; schedule: string; location: string; bodyNote: string } {
  const pending = item.kind === "reference" ? "待核对原文" : PENDING_TEXT[item.certainty];
  const shown = (value: string | null) => value !== null && value.trim().length > 0 ? value : pending;
  const bodyNote = item.kind === "reference"
    ? "参考标注 · 待团队复核"
    : item.certainty === "pending" ? "正在读取正文与资源"
    : item.certainty === "failed" ? "整理未完成，正文与资源状态待核对"
    : item.unread > 0 ? `${item.unread} 项媒体或附件尚未核读`
    : "已读取网页正文 · 尚未人工复核";
  return { deadline: shown(item.deadline), schedule: shown(item.schedule), location: shown(item.location), bodyNote };
}

/** One card can answer to several favorite ids; a card is shown if any of them is saved. */
export function splitFavorites(items: DiscoveryItem[], ids: string[]): { shown: DiscoveryItem[]; missing: string[] } {
  const shown = items.filter((item) => item.favorite_keys.some((key) => ids.includes(key)));
  const consumed = new Set(shown.flatMap((item) => item.favorite_keys));
  return { shown, missing: ids.filter((id) => !consumed.has(id)) };
}

export function sourceLabel(item: DiscoveryItem): string {
  const host=sourceHost(item.source_url);
  return item.kind==='collected'&&host?.endsWith('.sysu.edu.cn')?`学院官网 · ${host}`:host??"来源待核验";
}
