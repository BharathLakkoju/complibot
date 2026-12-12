"""demo_proof handles unreachable API without crashing."""

from __future__ import annotations

from scripts.demo_proof import _http_json, run_api_proof


def test_http_json_unreachable_returns_status_zero() -> None:
    status, body = _http_json("GET", "http://127.0.0.1:59999/health", timeout=1)
    assert status == 0
    assert "unreachable" in str(body.get("detail", ""))


def test_run_api_proof_down_api_records_failed_scenarios() -> None:
    scenarios = run_api_proof("http://127.0.0.1:59999")
    names = {s["name"]: s for s in scenarios}
    assert names["health"]["ok"] is False
    assert names["api_reachable"]["ok"] is False
    assert "make api" in names["api_reachable"]["detail"] or "ensure-local-api" in names[
        "api_reachable"
    ]["detail"]
