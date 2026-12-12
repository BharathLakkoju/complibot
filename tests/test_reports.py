"""JSON report generate and Owner sign-off."""

from __future__ import annotations

import pytest
from complibot.db.models import FindingRow, ReportVersion
from complibot.db.session import SessionLocal
from complibot.main import app
from complibot.schemas import Confidence, Finding, FindingProvenance
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select


async def _auth_client(email: str) -> tuple[AsyncClient, str, str]:
    transport = ASGITransport(app=app)
    client = AsyncClient(transport=transport, base_url="http://test")
    res = await client.post(
        "/v1/auth/register",
        json={"email": email, "name": "Owner", "password": "password-long-enough"},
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


@pytest.mark.asyncio
async def test_report_generate_and_sign_off_blocks_on_open() -> None:
    client, token, user_id = await _auth_client("report-owner@complibot.local")
    headers = {"Authorization": f"Bearer {token}"}
    proj = await client.post(
        "/v1/projects",
        headers=headers,
        json={"name": "Report Proj", "frameworkCodes": ["GDPR"]},
    )
    assert proj.status_code == 200, proj.text
    project_id = proj.json()["id"]

    from datetime import UTC, datetime

    from complibot.db.models import Project

    tenant_id = proj.json()["tenantId"]
    finding = Finding(
        id="fnd_reporttest000000000001",
        tenant_id=tenant_id,
        project_id=project_id,
        review_id="rev_reporttest00000000001",
        framework="GDPR",
        control_id="GDPR-32",
        control_ref="Art. 32",
        kind="partial",
        title="Security clause",
        severity="high",
        confidence=Confidence(score=0.7, band="medium", reason="test", calibrated=False),
        rationale="Synthetic rationale for report test.",
        citations=[],
        status="open",
        version=1,
        provenance=FindingProvenance(
            provider="mock",
            model_id="mock-v0",
            prompt_version="mock-1",
            pack_version="pack-yaml",
        ),
        created_at=datetime.now(UTC),
    )
    async with SessionLocal() as db:
        project = (
            await db.execute(select(Project).where(Project.id == project_id))
        ).scalar_one()
        assert project.tenant_id == tenant_id
        db.add(
            FindingRow(
                id=finding.id,
                tenant_id=tenant_id,
                project_id=project_id,
                review_id=finding.review_id,
                payload=finding.model_dump(by_alias=True, mode="json"),
                version=1,
            )
        )
        await db.commit()

    gen = await client.post(f"/v1/projects/{project_id}/reports", headers=headers)
    assert gen.status_code == 200, gen.text
    body = gen.json()
    assert body["status"] == "draft"
    assert body["payload"]["blocking"] == [finding.id]
    assert DISCLAIMER_SNIPPET in body["payload"]["disclaimer"]

    bad = await client.post(
        f"/v1/projects/{project_id}/reports/sign-off",
        headers=headers,
        json={"attested": True, "version": body["version"]},
    )
    assert bad.status_code == 400

    # Accept finding then sign off.
    async with SessionLocal() as db:
        row = (
            await db.execute(select(FindingRow).where(FindingRow.id == finding.id))
        ).scalar_one()
        payload = dict(row.payload)
        payload["status"] = "accepted"
        row.payload = payload
        await db.commit()

    gen2 = await client.post(f"/v1/projects/{project_id}/reports", headers=headers)
    assert gen2.status_code == 200
    draft = gen2.json()
    assert draft["payload"]["blocking"] == []

    signed = await client.post(
        f"/v1/projects/{project_id}/reports/sign-off",
        headers=headers,
        json={"attested": True, "version": draft["version"]},
    )
    assert signed.status_code == 200, signed.text
    assert signed.json()["status"] == "signed"
    assert signed.json()["signerId"] == user_id

    async with SessionLocal() as db:
        versions = (
            await db.execute(
                select(ReportVersion).where(
                    ReportVersion.project_id == project_id,
                    ReportVersion.tenant_id == tenant_id,
                )
            )
        ).scalars().all()
        assert any(v.status == "signed" for v in versions)

    await client.aclose()


DISCLAIMER_SNIPPET = "not legal advice"
