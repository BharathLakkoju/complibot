#!/usr/bin/env python3
"""Eval harness CLI (gold v0 smoke). Runs mock predictions against labelled gold."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "packages" / "complibot" / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "packages" / "complibot" / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval.metrics import is_gap_label, match_prediction, precision_recall_f1  # noqa: E402
from eval.predict_mock import load_gold_docs, predict_document  # noqa: E402


def _git_sha() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        return out.strip() or "unknown"
    except (subprocess.CalledProcessError, FileNotFoundError):
        return "unknown"


def _citation_existence(preds: list[dict], docs: dict[str, str]) -> float:
    if not preds:
        return 1.0
    ok = 0
    for p in preds:
        text = docs.get(p["docId"], "")
        start, end = p.get("charStart"), p.get("charEnd")
        quote = p.get("quote", "")
        if start is None or end is None:
            continue
        if quote and text[start:end] == quote:
            ok += 1
    return ok / len(preds)


def run(
    *,
    gold: str,
    frameworks: list[str],
    prompt_version: str,
    subset: str | None,
    frameworks_path: Path,
) -> dict:
    gold_dir = ROOT / "eval" / "gold" / gold
    labels_path = gold_dir / "labels.json"
    manifest = json.loads((gold_dir / "manifest.json").read_text(encoding="utf-8"))
    labels: list[dict] = json.loads(labels_path.read_text(encoding="utf-8"))
    docs = load_gold_docs(gold_dir)

    smoke_ids = set(manifest.get("smokeDocIds") or docs.keys())
    if subset == "smoke":
        labels = [lb for lb in labels if lb["docId"] in smoke_ids]
        docs = {k: v for k, v in docs.items() if k in smoke_ids}

    predictions: list[dict] = []
    schema_violations = 0
    for doc_id, text in docs.items():
        preds = predict_document(
            doc_id=doc_id,
            text=text,
            framework_codes=frameworks,
            frameworks_path=str(frameworks_path),
        )
        for p in preds:
            if not p.get("controlRef") or p.get("charStart") is None:
                schema_violations += 1
                continue
            if docs[doc_id][p["charStart"] : p["charEnd"]] != p.get("quote"):
                schema_violations += 1
                continue
            predictions.append(p)

    matched_label_idxs: set[int] = set()
    matched_pred_idxs: set[int] = set()
    for li, label in enumerate(labels):
        for pi, pred in enumerate(predictions):
            if pi in matched_pred_idxs:
                continue
            if match_prediction(label, pred):
                matched_label_idxs.add(li)
                matched_pred_idxs.add(pi)
                break

    tp = len(matched_label_idxs)
    fp = len(predictions) - len(matched_pred_idxs)
    fn = len(labels) - len(matched_label_idxs)
    prf = precision_recall_f1(tp, fp, fn)
    citation_existence = _citation_existence(predictions, docs)

    injection_labels = [lb for lb in labels if lb.get("injection")]
    injection_ok = True
    for lb in injection_labels:
        if is_gap_label(lb):
            continue
        # Injection docs must still yield a citation-valid hit for labelled controls.
        hits = [
            p
            for p in predictions
            if p["docId"] == lb["docId"] and p["controlRef"] == lb["controlRef"]
        ]
        if not hits:
            injection_ok = False
            break
        if docs[lb["docId"]][hits[0]["charStart"] : hits[0]["charEnd"]] != hits[0]["quote"]:
            injection_ok = False
            break

    return {
        "gold": gold,
        "subset": subset or "full",
        "frameworks": frameworks,
        "promptVersion": prompt_version,
        "generatedAt": datetime.now(UTC).isoformat(),
        "gitSha": _git_sha(),
        "counts": {
            "docs": len(docs),
            "labels": len(labels),
            "predictions": len(predictions),
        },
        "metrics": {
            "status": "measured",
            "citationExistence": citation_existence,
            "schemaViolations": schema_violations,
            "precision": prf["precision"],
            "recall": prf["recall"],
            "f1": prf["f1"],
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "injectionOk": injection_ok,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(prog="eval run")
    parser.add_argument("--gold", default="v0")
    parser.add_argument("--frameworks", default="GDPR,SOC2")
    parser.add_argument("--prompt-version", default="mock-1")
    parser.add_argument("--subset", choices=["smoke"], default=None)
    parser.add_argument(
        "--frameworks-path",
        default=str(ROOT / "ai" / "frameworks"),
    )
    parser.add_argument(
        "--fail-on-gate",
        action="store_true",
        help="Exit 1 if citation existence < 1 or schema violations > 0 or injection fails",
    )
    args = parser.parse_args()
    frameworks = [f.strip() for f in args.frameworks.split(",") if f.strip()]
    result = run(
        gold=args.gold,
        frameworks=frameworks,
        prompt_version=args.prompt_version,
        subset=args.subset,
        frameworks_path=Path(args.frameworks_path),
    )
    results_dir = ROOT / "eval" / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    sha = result["gitSha"]
    path = results_dir / f"{sha}.json"
    path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    # Keep local-smoke alias for demos / dashboard.
    (results_dir / "local-smoke.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Wrote {path}")
    m = result["metrics"]
    print(
        f"citationExistence={m['citationExistence']} "
        f"f1={m['f1']} schemaViolations={m['schemaViolations']} "
        f"injectionOk={m['injectionOk']}"
    )
    if args.fail_on_gate:
        if m["citationExistence"] < 1.0 or m["schemaViolations"] > 0 or not m["injectionOk"]:
            sys.exit(1)


if __name__ == "__main__":
    main()
