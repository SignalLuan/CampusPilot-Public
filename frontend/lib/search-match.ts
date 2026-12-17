import searchTerms from "../../contracts/search-terms.json" with { type: "json" };

/** Small, reviewed campus wording groups; no model, fuzzy spelling or category expansion. */
export const SEARCH_TERM_GROUPS: readonly (readonly string[])[] = searchTerms.groups;

const normalize = (value: string) => value.normalize("NFKC").toLowerCase().trim().replace(/\s+/gu, " ");
const escape = (value: string) => value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const aliases = SEARCH_TERM_GROUPS.flatMap((group) => group.map((term) => ({ term, group })))
  .sort((left, right) => right.term.length - left.term.length);
const aliasPattern = new RegExp(aliases.map(({ term }) => escape(term)).join("|"), "gu");
const byTerm = new Map(aliases.map(({ term, group }) => [term, group]));

function expandedPattern(token: string): RegExp | null {
  let pattern = "", previous = 0, expanded = false;
  for (const match of token.matchAll(aliasPattern)) {
    pattern += escape(token.slice(previous, match.index));
    pattern += `(?:${byTerm.get(match[0])!.map(escape).join("|")})`;
    previous = match.index + match[0].length;
    expanded = true;
  }
  return expanded ? new RegExp(pattern + escape(token.slice(previous)), "u") : null;
}

/**
 * 2 = every query token appears literally; 1 = reviewed wording expansion; 0 = no match.
 * Whitespace separates required tokens. Inside each token, preserve the complete phrase:
 * 摄影比赛 can match 摄影大赛, but cannot match 摄影讲座 plus 英语大赛.
 * Empty queries match all. Search only the caller-supplied, already-visible text.
 */
export function searchMatch(query: string, text: string): number {
  const tokens = normalize(query).split(" ").filter(Boolean);
  const haystack = normalize(text);
  if (tokens.every((token) => haystack.includes(token))) return 2;
  return tokens.every((token) => haystack.includes(token) || expandedPattern(token)?.test(haystack)) ? 1 : 0;
}
