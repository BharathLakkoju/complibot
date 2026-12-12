"""Unit tests for eval matching helpers."""

from eval.metrics import char_iou, match_prediction, precision_recall_f1


def test_char_iou_overlap() -> None:
    assert char_iou(0, 10, 5, 15) == 0.5 / 1.5 * 1  # inter 5, union 15
    assert abs(char_iou(0, 10, 5, 15) - 5 / 15) < 1e-9


def test_char_iou_gap_none() -> None:
    assert char_iou(None, None, 0, 5) == 0.0


def test_match_prediction_iou() -> None:
    label = {
        "docId": "d1",
        "controlRef": "Art. 32",
        "charStart": 0,
        "charEnd": 20,
        "verdict": "partial",
    }
    pred = {
        "docId": "d1",
        "controlRef": "Art. 32",
        "charStart": 2,
        "charEnd": 18,
        "kind": "partial",
    }
    assert match_prediction(label, pred) is True


def test_match_gap_on_doc_control() -> None:
    label = {
        "docId": "d1",
        "controlRef": "Art. 32",
        "charStart": None,
        "charEnd": None,
        "verdict": "gap",
    }
    pred = {"docId": "d1", "controlRef": "Art. 32", "charStart": None, "kind": "gap"}
    assert match_prediction(label, pred) is True


def test_precision_recall_f1() -> None:
    m = precision_recall_f1(2, 1, 1)
    assert m["precision"] == 2 / 3
    assert m["recall"] == 2 / 3
    assert m["f1"] is not None
