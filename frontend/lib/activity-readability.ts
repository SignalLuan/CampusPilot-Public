import type { ActivityEvidence } from "./import-report.ts";

/** One displayed item: a complete matter, not one OCR fragment. */
export type ReadabilityEntry = { text: string; evidence: ActivityEvidence[] };
export type ReadabilityMode = "reflowed" | "fragments";

// Decorative frames only: they carry no meaning and are display noise, never content.
const DECORATION = "\\u2756\\u25c6\\u25c7\\u25a0\\u25a1\\u25cf\\u25cb\\u2605\\u2606\\u25b6\\u25ba\\u276f\\u2022";
const DECORATION_EDGE = new RegExp(`^[\\s${DECORATION}]+|[\\s${DECORATION}]+$`, "g");
// CJK ideographs and Chinese punctuation only. Full-width digits, full-width Latin letters,
// ASCII words, numbers and URLs all keep their spaces, so a word boundary or a group of
// numbers is never rewritten by the display layer.
const CJK_IDEOGRAPH = "\\u3400-\\u4dbf\\u4e00-\\u9fff\\u3005\\u3007";
const CJK_PUNCTUATION = "\\u3000-\\u303f\\uff01-\\uff0f\\uff1a-\\uff20\\uff3b-\\uff40\\uff5b-\\uff65";
const CJK_SIDE = CJK_IDEOGRAPH + CJK_PUNCTUATION;
const CJK_GAP = new RegExp(`(?<=[${CJK_SIDE}])[\\t ]+(?=[${CJK_SIDE}])`, "g");

const SOFT_END = /[、，,：:；;（(“‘【《]$/;
// Trailing characters that cannot end a sentence. 地/得 are deliberately absent: a noun
// such as 居住地 ends a clause. 等 is absent too: it closes a list, so the next fragment is
// a new subject and must not be glued to the list.
const LINK_END = /[的和与及并或在为对把被将从按以于是有无非则可能须应要需得让使而如若因虽但可]$/;
const LINK_START = /^(?:和|及|与|并|或|以及|其中|包括|同时|另外|此外|否则|[\d０-９])/;
const SENTENCE_END = /[。！？!?；;]$/;
const MARKER_START = /^(?:\d{1,2}[.、)）]|（\d{1,2}）|\(\d{1,2}\)|[一二三四五六七八九十]{1,3}、|[①-⑳])/;
// A line that itself is a field label starts a new field; it is never folded into the value
// above it. The label must contain Chinese, so `https://…` is a value and not a label.
const FIELD_LABEL = /^(?=[^：:\n]*[\u4e00-\u9fff])[^：:\n]{1,12}[：:]/;
const TAIL_LIMIT = 8;
const CJK_TAIL = new RegExp(`[${CJK_SIDE}]$`);

/** Remove display-only noise. The stored excerpt is never touched by this. */
export function cleanDisplayText(value: string): string {
  return value
    .replace(/\r\n?/g, "\n")
    .split("\n")
    .map((line) => line.replace(DECORATION_EDGE, "").replace(CJK_GAP, "").trim())
    // A bare numeral can be a quota, an amount, a count or a step, so it is kept. Only the
    // empty result of the cleanup is dropped.
    .filter((line) => line.length > 0)
    .join("\n")
    .trim();
}

function joinText(left: string, right: string): string {
  if (/\s$/.test(left) || /^\s/.test(right)) return `${left}${right}`;
  // A Chinese side closes up, including before a URL or a digit. A space is only kept
  // between two Latin/digit sides, where it carries word meaning.
  if (CJK_TAIL.test(left)) return `${left}${right}`;
  return `${left} ${right}`;
}

/**
 * Group stored fragments into complete matters.
 *
 * Only structural cues break an item: a list marker, a finished sentence, or a fragment
 * that does not continue the previous one. Nothing is inferred, so an unclear boundary
 * stays a boundary instead of inventing a merge.
 */
export function groupActivityItems(items: { text: string; evidence: ActivityEvidence[] }[]): { entries: ReadabilityEntry[]; mode: ReadabilityMode } {
  const cleaned = items
    .map((item) => ({ text: cleanDisplayText(item.text), evidence: item.evidence }))
    .filter((item) => item.text.length > 0);
  const entries: ReadabilityEntry[] = [];
  for (let index = 0; index < cleaned.length; index++) {
    const item = cleaned[index];
    const previous = entries.at(-1);
    const next = cleaned[index + 1];
    // A line break can fall inside one sentence: a short unpunctuated head followed by a
    // short tail that ends the sentence. Only that shape is joined, so a list of short
    // items (材料名称) keeps one item per line.
    const headOfSplit = next !== undefined
      && !SENTENCE_END.test(item.text)
      && item.text.length <= TAIL_LIMIT
      && SENTENCE_END.test(next.text)
      && next.text.length <= TAIL_LIMIT;
    const tailOfSplit = previous !== undefined
      && !SENTENCE_END.test(previous.text)
      && item.text.length <= TAIL_LIMIT
      && SENTENCE_END.test(item.text);
    // A different source is a hard boundary: two images, or the body and an image, never
    // become one sentence.
    const previousSources = new Set((previous?.evidence ?? []).map((entry) => entry.source_id));
    const itemSources = item.evidence.map((entry) => entry.source_id);
    const sameSource = itemSources.length === 0 && previousSources.size === 0
      ? true
      : itemSources.some((id) => previousSources.has(id));
    const continues = previous !== undefined
      && sameSource
      && !FIELD_LABEL.test(item.text)
      && !MARKER_START.test(item.text)
      && !SENTENCE_END.test(previous.text)
      && (SOFT_END.test(previous.text) || LINK_END.test(previous.text) || LINK_START.test(item.text) || headOfSplit || tailOfSplit);
    if (continues) {
      previous.text = joinText(previous.text, item.text);
      previous.evidence = [...previous.evidence, ...item.evidence];
    } else {
      entries.push({ text: item.text, evidence: [...item.evidence] });
    }
  }
  // A section that is mostly short unpunctuated lines is a source list, and the page must
  // say so instead of presenting it as a summary.
  const sourceLines = entries.filter((entry) => !SENTENCE_END.test(entry.text) && entry.text.length <= 40).length;
  const looksLikeList = entries.length >= 4 && sourceLines * 10 >= entries.length * 6;
  return { entries, mode: looksLikeList ? "fragments" : "reflowed" };
}

export function fragmentsNote(entries: number): string | null {
  return entries > 2 ? "以下按原文分条显示：条目边界来自原文换行，未做归纳，请对照原文核对。" : null;
}
