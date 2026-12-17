"""Deterministic campus search wording shared with the frontend; no model calls."""

import json
from pathlib import Path
import re
import unicodedata


SEARCH_TERM_GROUPS = tuple(tuple(group) for group in json.loads(
    (Path(__file__).resolve().parents[2] / "contracts/search-terms.json").read_text(encoding="utf-8")
)["groups"])
_BY_TERM = {term: group for group in SEARCH_TERM_GROUPS for term in group}
_ALIASES = re.compile("|".join(re.escape(term) for term in sorted(_BY_TERM, key=len, reverse=True)))


def _normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).lower().split())


def _expanded_pattern(token: str) -> re.Pattern | None:
    parts = []
    previous = 0
    for match in _ALIASES.finditer(token):
        parts.extend((re.escape(token[previous:match.start()]),
                      "(?:" + "|".join(re.escape(term) for term in _BY_TERM[match.group()]) + ")"))
        previous = match.end()
    if not parts:
        return None
    parts.append(re.escape(token[previous:]))
    return re.compile("".join(parts))


def search_match(query: str, text: str) -> int:
    """Return 2 for all literal tokens, 1 for known phrase expansion, or 0.

    Whitespace-separated tokens are all required. Preserve the surrounding words
    inside each token so 摄影比赛 cannot match 摄影讲座 plus 英语大赛.
    Empty queries match all. Callers supply only text the viewer may already read.
    """
    tokens = _normalize(query).split()
    haystack = _normalize(text)
    if all(token in haystack for token in tokens):
        return 2
    for token in tokens:
        if token in haystack:
            continue
        pattern = _expanded_pattern(token)
        if pattern is None or pattern.search(haystack) is None:
            return 0
    return 1
