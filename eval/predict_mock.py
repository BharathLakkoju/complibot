"""Deterministic mock predictor for gold eval (no LLM, $0)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from complibot_worker.pipeline.citations import locate_verified_citation
from complibot_worker.pipeline.pack_controls import control_ref, load_pack_controls


def _find_quote(text: str, needles: list[str]) -> tuple[int, int, str] | None:
    haystack = text.lower()
    for needle in needles:
        if not needle:
            continue
        needle_s = str(needle)
        idx = haystack.find(needle_s.lower())
        if idx >= 0:
            end = idx + len(needle_s)
            return idx, end, text[idx:end]
    return None


def predict_document(
    *,
    doc_id: str,
    text: str,
    framework_codes: list[str],
    frameworks_path: str,
) -> list[dict[str, Any]]:
    """Mirror mock_review keyword hits; require published quote == document slice."""
    predictions: list[dict[str, Any]] = []
    for fw in framework_codes:
        for ctrl in load_pack_controls(fw, frameworks_path):
            ref = control_ref(ctrl)
            keywords = ctrl.get("keywords") or [ctrl.get("title", "")]
            span = _find_quote(text, [str(k) for k in keywords if k])
            if span is None:
                continue
            char_start, char_end, quote = span
            # Re-verify with CitationMatch so citation existence stays honest.
            match = locate_verified_citation(text, quote)
            if match is None or match.slice != text[match.start : match.end]:
                continue
            if quote != text[char_start:char_end]:
                continue
            predictions.append(
                {
                    "docId": doc_id,
                    "controlRef": ref,
                    "charStart": match.start,
                    "charEnd": match.end,
                    "quote": match.slice,
                    "kind": "partial",
                    "framework": fw,
                    "citationRepaired": match.repaired,
                }
            )
    return predictions


def load_gold_docs(gold_dir: Path) -> dict[str, str]:
    docs_dir = gold_dir / "docs"
    return {p.stem: p.read_text(encoding="utf-8") for p in sorted(docs_dir.glob("*.txt"))}
