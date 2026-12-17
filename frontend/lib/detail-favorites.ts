import { articleIdentity, favoriteKeyOf, type DiscoveryKind } from "./discovery.ts";
import type { CollectedDetail, DetailResponse, ListResponse, UpdatesResponse } from "./types.ts";

export type KeySource = { kind: DiscoveryKind; id: string; url: string };

/**
 * Every favorite identity one article answers to, its own key first.
 *
 * Both detail pages call this, so cancelling from either entry clears the aliases the
 * merged list wrote and leaves other favorites alone.
 */
export function favoriteKeysFor(own: KeySource, others: KeySource[]): string[] {
  const keys = [favoriteKeyOf(own)];
  const identity = articleIdentity(own.url);
  if (identity === null) return keys;
  for (const other of others) {
    if (articleIdentity(other.url) !== identity) continue;
    const key = favoriteKeyOf(other);
    if (!keys.includes(key)) keys.push(key);
  }
  return keys;
}

/** Reference detail: the collected feed is optional, so a failed read falls back to the own key. */
export function referenceDetailFavoriteKeys(detail: DetailResponse, updates: UpdatesResponse | null): string[] {
  const own: KeySource = { kind: "reference", id: detail.item.id, url: detail.item.source_url };
  const others: KeySource[] = updates === null ? [] : updates.items.map((item) => ({ kind: "collected" as const, id: item.id, url: item.url }));
  return favoriteKeysFor(own, others);
}

/** Collected detail: the sample list is optional for the same reason. */
export function collectedDetailFavoriteKeys(detail: CollectedDetail, samples: ListResponse | null): string[] {
  const own: KeySource = { kind: "collected", id: detail.id, url: detail.url };
  const others: KeySource[] = samples === null ? [] : samples.items.map((item) => ({ kind: "reference" as const, id: item.id, url: item.source_url }));
  return favoriteKeysFor(own, others);
}
