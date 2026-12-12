"""URL site-scan API: crawl ingest, score, export."""

from __future__ import annotations

from typing import Any

import pytest
from complibot.main import app
from complibot.services import scans as scans_service
from complibot.services.scans import compute_score, render_markdown_export
from httpx import ASGITransport, AsyncClient


async def _auth_client(email: str) -> tuple[AsyncClient, str, str]:
    transport = ASGITransport(app=app)
    client = AsyncClient(transport=transport, base_url="http://test")
    res = await client.post(
        "/v1/auth/register",
        json={"email": email, "name": "Scanner", "password": "password-long-enough"},
    )
    if res.status_code >= 400:
        res = await client.post(
            "/v1/auth/login",
            json={"email": email, "password": "password-long-enough"},
        )
    assert res.status_code == 200, res.text
    token = res.json()["accessToken"]
    me = await client.get("/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    return client, token, me.json()["id"]


def test_compute_score_penalties() -> None:
    findings = [
        {"status": "open", "severity": "critical", "kind": "gap", "framework": "GDPR", "controlRef": "A"},
        {"status": "open", "severity": "high", "kind": "violation", "framework": "GDPR", "controlRef": "B"},
        {"status": "accepted", "severity": "critical", "kind": "gap", "framework": "GDPR", "controlRef": "C"},
        # partial / keyword hits must not tank the score
        {"status": "open", "severity": "critical", "kind": "partial", "framework": "GDPR", "controlRef": "D"},
        {"status": "open", "severity": "high", "kind": "partial", "framework": "SOC2", "controlRef": "E"},
    ]
    score, breakdown = compute_score(findings=findings, found_kinds={"privacy", "terms"})
    assert breakdown.severity_penalty == 18 + 10
    assert breakdown.coverage_penalty == 5  # missing cookie only
    assert score == 100 - 28 - 5
    assert "cookie" in breakdown.missing_kinds


def test_compute_score_full_coverage_no_gaps_is_100() -> None:
    findings = [
        {"status": "open", "severity": "high", "kind": "partial", "controlRef": "X"},
        {"status": "open", "severity": "critical", "kind": "partial", "controlRef": "Y"},
    ]
    score, breakdown = compute_score(
        findings=findings,
        found_kinds={"privacy", "terms", "cookie"},
    )
    assert breakdown.severity_penalty == 0
    assert breakdown.coverage_penalty == 0
    assert score == 100


def test_render_markdown_includes_disclaimer() -> None:
    md = render_markdown_export(
        {
            "seedUrl": "https://example.com",
            "score": 72,
            "status": "ready",
            "pages": [{"kind": "privacy", "url": "https://example.com/privacy", "found": True}],
            "findings": [
                {
                    "severity": "high",
                    "title": "Missing retention",
                    "controlRef": "Art. 5",
                    "framework": "GDPR",
                    "rationale": "No retention period stated.",
                    "remediation": {"summary": "Add a retention clause."},
                    "confidence": {"score": 0.8},
                }
            ],
            "disclaimer": "Not legal advice.",
        }
    )
    assert "Site scan report" in md
    assert "Missing retention" in md
    assert "Add a retention clause." in md
    assert "Not legal advice." in md


def _silence_bg_pipeline(monkeypatch: pytest.MonkeyPatch) -> None:
    import complibot.routers.scans as scans_router

    async def _noop(_scan_id: str, _user_id: str) -> None:
        return None

    monkeypatch.setattr(scans_router, "run_scan_pipeline", _noop)


@pytest.mark.asyncio
async def test_scan_happy_path_mocked_crawler(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_crawl(_settings: Any, *, seed_url: str) -> dict[str, Any]:
        assert "example.com" in seed_url
        return {
            "pages": [
                {
                    "url": "https://example.com/privacy",
                    "kind": "privacy",
                    "title": "Privacy",
                    "text": (
                        "We process personal data under GDPR. Security measures include "
                        "encryption and access control. Data subject rights include access "
                        "and erasure. Subprocessor list is maintained for SOC2."
                    ),
                    "statusCode": 200,
                },
                {
                    "url": "https://example.com/terms",
                    "kind": "terms",
                    "title": "Terms",
                    "text": (
                        "These terms of service govern use of the product. Limitation of "
                        "liability and governing law apply. Confidentiality obligations "
                        "bind both parties."
                    ),
                    "statusCode": 200,
                },
                {
                    "url": "https://example.com/cookies",
                    "kind": "cookie",
                    "title": "Cookies",
                    "text": (
                        "We use cookies for analytics and consent management. You may "
                        "withdraw consent at any time via cookie settings."
                    ),
                    "statusCode": 200,
                },
            ],
            "missingKinds": [],
        }

    monkeypatch.setattr(scans_service, "call_crawler", fake_crawl)
    _silence_bg_pipeline(monkeypatch)

    client, token, user_id = await _auth_client("scan-happy@complibot.local")
    headers = {"Authorization": f"Bearer {token}"}
    created = await client.post(
        "/v1/scans",
        headers=headers,
        json={"url": "https://example.com"},
    )
    assert created.status_code == 200, created.text
    scan_id = created.json()["id"]
    assert created.json()["status"] == "queued"

    await scans_service.run_scan_pipeline(scan_id, user_id)

    got = await client.get(f"/v1/scans/{scan_id}", headers=headers)
    assert got.status_code == 200, got.text
    ready = got.json()
    assert ready["status"] == "ready", ready
    assert ready["score"] is not None
    assert ready["reviewId"]
    assert len([p for p in ready["pages"] if p["found"]]) == 3

    exp_json = await client.get(f"/v1/scans/{scan_id}/export?format=json", headers=headers)
    assert exp_json.status_code == 200
    assert "application/json" in exp_json.headers["content-type"]
    body = exp_json.json()
    assert body["scanId"] == scan_id
    assert "disclaimer" in body

    exp_md = await client.get(f"/v1/scans/{scan_id}/export?format=md", headers=headers)
    assert exp_md.status_code == 200
    assert "text/markdown" in exp_md.headers["content-type"]
    assert "Site scan report" in exp_md.text

    await client.aclose()


@pytest.mark.asyncio
async def test_scan_missing_policies(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_crawl(_settings: Any, *, seed_url: str) -> dict[str, Any]:
        return {"pages": [], "missingKinds": ["privacy", "terms", "cookie"]}

    monkeypatch.setattr(scans_service, "call_crawler", fake_crawl)
    _silence_bg_pipeline(monkeypatch)

    client, token, user_id = await _auth_client("scan-miss@complibot.local")
    headers = {"Authorization": f"Bearer {token}"}
    created = await client.post(
        "/v1/scans",
        headers=headers,
        json={"url": "https://empty.example"},
    )
    assert created.status_code == 200
    scan_id = created.json()["id"]

    await scans_service.run_scan_pipeline(scan_id, user_id)

    got = await client.get(f"/v1/scans/{scan_id}", headers=headers)
    final = got.json()
    assert final["status"] == "failed"
    assert final["errorCode"] == "no_policies"
    await client.aclose()
