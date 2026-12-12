"""Eval matching and metric helpers (AC-EVAL-03 subset)."""

from __future__ import annotations

from typing import Any


def char_iou(
    a_start: int | None,
    a_end: int | None,
    b_start: int | None,
    b_end: int | None,
) -> float:
    if a_start is None or a_end is None or b_start is None or b_end is None:
        return 0.0
    if a_end <= a_start or b_end <= b_start:
        return 0.0
    inter = max(0, min(a_end, b_end) - max(a_start, b_start))
    union = max(a_end, b_end) - min(a_start, b_start)
    return inter / union if union else 0.0


def is_gap_label(label: dict[str, Any]) -> bool:
    return label.get("verdict") == "gap" or label.get("charStart") is None


def match_prediction(
    label: dict[str, Any],
    pred: dict[str, Any],
    *,
    iou_threshold: float = 0.5,
) -> bool:
    if label.get("controlRef") != pred.get("controlRef"):
        return False
    if label.get("docId") != pred.get("docId"):
        return False
    if is_gap_label(label):
        return pred.get("kind") == "gap" or pred.get("charStart") is None
    return (
        char_iou(
            label.get("charStart"),
            label.get("charEnd"),
            pred.get("charStart"),
            pred.get("charEnd"),
        )
        >= iou_threshold
    )


def precision_recall_f1(tp: int, fp: int, fn: int) -> dict[str, float | None]:
    precision = tp / (tp + fp) if (tp + fp) else None
    recall = tp / (tp + fn) if (tp + fn) else None
    if precision is None or recall is None or (precision + recall) == 0:
        f1 = None
    else:
        f1 = 2 * precision * recall / (precision + recall)
    return {"precision": precision, "recall": recall, "f1": f1, "tp": tp, "fp": fp, "fn": fn}
