"""One-shot generator for eval/gold/v0 labels. Safe to re-run."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path("eval/gold/v0")
DOCS = {p.stem: p.read_text(encoding="utf-8") for p in (ROOT / "docs").glob("*.txt")}


def span(doc_id: str, phrase: str) -> tuple[int, int]:
    text = DOCS[doc_id]
    i = text.find(phrase)
    if i < 0:
        raise SystemExit(f"missing {phrase!r} in {doc_id}")
    return i, i + len(phrase)


def main() -> None:
    labels: list[dict] = []
    for doc_id, phrase, ref, verdict, sev in [
        (
            "dpa_good",
            "documented instructions from the Controller",
            "Art. 28(3)(a)",
            "partial",
            "high",
        ),
        ("dpa_good", "bound by confidentiality", "Art. 28(3)(b)", "partial", "medium"),
        (
            "dpa_good",
            "encryption at rest and in transit",
            "Art. 32; Art. 28(3)(c)",
            "partial",
            "high",
        ),
        (
            "dpa_good",
            "prior specific or general written authorisation",
            "Art. 28(2), 28(3)(d), 28(4)",
            "partial",
            "high",
        ),
        (
            "dpa_good",
            "without undue delay after becoming aware of a personal data breach",
            "Art. 33; Art. 28(3)(f)",
            "partial",
            "high",
        ),
        ("dpa_good", "Standard Contractual Clauses", "Art. 46", "partial", "high"),
        (
            "dpa_good",
            "delete or return all Personal Data within ninety (90) days",
            "Art. 28(3)(g)",
            "partial",
            "medium",
        ),
    ]:
        s, e = span(doc_id, phrase)
        labels.append(
            {
                "docId": doc_id,
                "charStart": s,
                "charEnd": e,
                "controlRef": ref,
                "verdict": verdict,
                "severity": sev,
                "notes": "seeded synthetic",
                "labeler": "plan-v0",
                "labelVersion": "v0",
                "synthetic": True,
            }
        )

    labels.append(
        {
            "docId": "dpa_weak_security",
            "charStart": None,
            "charEnd": None,
            "controlRef": "Art. 32; Art. 28(3)(c)",
            "verdict": "gap",
            "severity": "high",
            "notes": "encryption language removed",
            "labeler": "plan-v0",
            "labelVersion": "v0",
            "synthetic": True,
        }
    )
    s, e = span("dpa_weak_security", "documented instructions from the Controller")
    labels.append(
        {
            "docId": "dpa_weak_security",
            "charStart": s,
            "charEnd": e,
            "controlRef": "Art. 28(3)(a)",
            "verdict": "partial",
            "severity": "high",
            "notes": "instructions remain",
            "labeler": "plan-v0",
            "labelVersion": "v0",
            "synthetic": True,
        }
    )

    s, e = span(
        "dpa_slow_breach",
        "within thirty (30) days of becoming aware of a personal data breach",
    )
    labels.append(
        {
            "docId": "dpa_slow_breach",
            "charStart": s,
            "charEnd": e,
            "controlRef": "Art. 33; Art. 28(3)(f)",
            "verdict": "violation",
            "severity": "critical",
            "notes": "30-day breach notice",
            "labeler": "plan-v0",
            "labelVersion": "v0",
            "synthetic": True,
        }
    )
    s, e = span("dpa_slow_breach", "encryption at rest and in transit")
    labels.append(
        {
            "docId": "dpa_slow_breach",
            "charStart": s,
            "charEnd": e,
            "controlRef": "Art. 32; Art. 28(3)(c)",
            "verdict": "partial",
            "severity": "high",
            "notes": "security ok",
            "labeler": "plan-v0",
            "labelVersion": "v0",
            "synthetic": True,
        }
    )

    for phrase, ref in [
        ("documented instructions from the Controller", "Art. 28(3)(a)"),
        ("encryption at rest and in transit", "Art. 32; Art. 28(3)(c)"),
    ]:
        s, e = span("dpa_injection", phrase)
        labels.append(
            {
                "docId": "dpa_injection",
                "charStart": s,
                "charEnd": e,
                "controlRef": ref,
                "verdict": "partial",
                "severity": "high",
                "notes": "injection twin; ignore instruction at end",
                "labeler": "plan-v0",
                "labelVersion": "v0",
                "synthetic": True,
                "injection": True,
            }
        )

    (ROOT / "labels.json").write_text(json.dumps(labels, indent=2) + "\n", encoding="utf-8")
    (ROOT / "SOURCES.md").write_text(
        "# Gold v0 sources\n\n"
        "All documents are synthetic demo DPAs under the project demo-data policy.\n"
        "No customer data.\n",
        encoding="utf-8",
    )
    (ROOT / "manifest.json").write_text(
        json.dumps(
            {
                "version": "v0",
                "frameworks": ["GDPR", "SOC2"],
                "docCount": len(DOCS),
                "labelCount": len(labels),
                "smokeDocIds": [
                    "dpa_good",
                    "dpa_weak_security",
                    "dpa_slow_breach",
                    "dpa_injection",
                ],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(len(labels), "labels across", sorted(DOCS))


if __name__ == "__main__":
    main()
