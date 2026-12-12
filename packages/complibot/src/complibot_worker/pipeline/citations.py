"""Citation offset verification for review findings."""

from __future__ import annotations

import re
from typing import Literal, NamedTuple

from complibot.schemas import FindingKind, Severity

_SEVERITIES: set[str] = {"critical", "high", "medium", "low", "info"}
_KINDS: set[str] = {"violation", "gap", "partial", "compliant"}

CitationMode = Literal["exact", "case_fold", "whitespace"]


class CitationMatch(NamedTuple):
    """Verified span in document text. `slice` always equals `text[start:end]`."""

    start: int
    end: int
    slice: str
    mode: CitationMode

    @property
    def repaired(self) -> bool:
        return self.mode != "exact"


def coerce_severity(value: object) -> Severity:
    s = str(value or "medium").lower()
    return s if s in _SEVERITIES else "medium"


def coerce_kind(value: object) -> FindingKind | None:
    s = str(value or "").lower()
    return s if s in _KINDS else None


def locate_verified_citation(text: str, quote: str) -> CitationMatch | None:
    """Return offsets when quote matches a contiguous excerpt of text (document casing)."""
    if not quote:
        return None
    idx = text.find(quote)
    if idx >= 0:
        end = idx + len(quote)
        slice_ = text[idx:end]
        if slice_ == quote:
            return CitationMatch(idx, end, slice_, "exact")

    lower_text = text.lower()
    lower_quote = quote.lower()
    idx = lower_text.find(lower_quote)
    if idx >= 0:
        end = idx + len(quote)
        return CitationMatch(idx, end, text[idx:end], "case_fold")

    words = [w for w in quote.split() if w]
    if not words:
        return None
    pattern = r"\s+".join(re.escape(word) for word in words)
    match = re.search(pattern, text, flags=re.IGNORECASE)
    if match is None:
        return None
    start, end = match.start(), match.end()
    return CitationMatch(start, end, text[start:end], "whitespace")
