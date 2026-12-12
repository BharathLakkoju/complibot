"""Build and lock versioned project JSON reports."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from complibot.db.models import Document, FindingRow, Project, ReportVersion, Review
from complibot.exceptions import BadRequest, Conflict, Forbidden, NotFound
from complibot.ids import new_id
from complibot.schemas import Finding
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

DISCLAIMER = (
    "This tool provides automated analysis to support review by qualified professionals. "
    "It is not legal advice, does not establish compliance with any law or standard, and may "
    "contain errors. Findings and suggested language must be reviewed by appropriately "
    "qualified legal and compliance personnel before reliance."
)

ATTESTATION = (
    "I attest that I have reviewed this report and the human decisions recorded herein, "
    "and I authorize locking this version for audit purposes."
)


def _finding_status(payload: dict[str, Any]) -> str:
    return str(payload.get("status") or "open")


async def _project_findings(
    db: AsyncSession, *, tenant_id: str, project_id: str
) -> list[dict[str, Any]]:
    result = await db.execute(
        select(FindingRow).where(
            FindingRow.tenant_id == tenant_id,
            FindingRow.project_id == project_id,
        )
    )
    return [row.payload for row in result.scalars().all()]


async def compose_report_payload(
    db: AsyncSession,
    *,
    project: Project,
    version: int,
    status: str,
) -> dict[str, Any]:
    findings = await _project_findings(db, tenant_id=project.tenant_id, project_id=project.id)
    docs = (
        await db.execute(
            select(Document).where(
                Document.tenant_id == project.tenant_id,
                Document.project_id == project.id,
            )
        )
    ).scalars().all()
    reviews = (
        await db.execute(
            select(Review).where(
                Review.tenant_id == project.tenant_id,
                Review.project_id == project.id,
            )
        )
    ).scalars().all()

    included: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    escalated: list[dict[str, Any]] = []
    blocking: list[str] = []
    for payload in findings:
        st = _finding_status(payload)
        fid = str(payload.get("id", ""))
        if st == "open":
            blocking.append(fid)
        elif st == "rejected":
            rejected.append(payload)
        elif st == "escalated":
            escalated.append(payload)
        elif st in ("accepted", "edited"):
            included.append(payload)

    sections: list[dict[str, Any]] = []
    for fw in project.framework_codes:
        fw_findings = [f for f in included if f.get("framework") == fw]
        sections.append(
            {
                "framework": fw,
                "preview": fw in ("ISO27001", "HIPAA", "INTERNAL"),
                "findings": fw_findings,
                "emptyMessage": (
                    None
                    if fw_findings
                    else f"No issues found for {fw} in this document"
                ),
                "coverage": {
                    "assessed": len([f for f in findings if f.get("framework") == fw]),
                    "included": len(fw_findings),
                },
            }
        )

    model_ids = sorted(
        {
            str((f.get("provenance") or {}).get("modelId") or "")
            for f in findings
            if (f.get("provenance") or {}).get("modelId")
        }
    )
    prompt_versions = sorted(
        {
            str((f.get("provenance") or {}).get("promptVersion") or "")
            for f in findings
            if (f.get("provenance") or {}).get("promptVersion")
        }
    )

    return {
        "reportId": project.id,
        "version": version,
        "status": "provisional" if status == "draft" else status,
        "generatedAt": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "disclaimer": DISCLAIMER,
        "scope": {
            "documents": [
                {"id": d.id, "filename": d.filename, "pageCount": d.page_count} for d in docs
            ],
            "frameworks": list(project.framework_codes),
            "reviews": [{"id": r.id, "status": r.status} for r in reviews],
            "models": model_ids,
            "promptVersions": prompt_versions,
        },
        "executiveSummary": (
            f"Review of {project.name}: {len(included)} decided findings included, "
            f"{len(rejected)} rejected, {len(escalated)} escalated, "
            f"{len(blocking)} undecided blocking sign-off."
        ),
        "sections": sections,
        "appendixRejected": rejected,
        "openEscalations": escalated,
        "blocking": blocking,
        "signoff": None,
    }


async def generate_draft_report(
    db: AsyncSession,
    *,
    project_id: str,
    tenant_id: str,
) -> ReportVersion:
    project = (
        await db.execute(
            select(Project).where(Project.id == project_id, Project.tenant_id == tenant_id)
        )
    ).scalar_one_or_none()
    if project is None:
        raise NotFound()

    existing = (
        await db.execute(
            select(ReportVersion)
            .where(
                ReportVersion.project_id == project_id,
                ReportVersion.tenant_id == tenant_id,
            )
            .order_by(ReportVersion.version.desc())
        )
    ).scalars().all()
    next_version = (existing[0].version + 1) if existing else 1
    for row in existing:
        if row.status == "draft":
            # Replace unsigned draft in place by superseding numbering only when signed exists.
            pass
        if row.status == "signed":
            row.status = "superseded"

    # If latest is an unsigned draft, overwrite it instead of minting endless drafts.
    if existing and existing[0].status == "draft":
        row = existing[0]
        payload = await compose_report_payload(
            db, project=project, version=row.version, status="draft"
        )
        row.payload = payload
        row.status = "draft"
        await db.commit()
        await db.refresh(row)
        return row

    payload = await compose_report_payload(
        db, project=project, version=next_version, status="draft"
    )
    row = ReportVersion(
        id=new_id("rpt"),
        tenant_id=tenant_id,
        project_id=project_id,
        version=next_version,
        status="draft",
        payload=payload,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


async def sign_off_report(
    db: AsyncSession,
    *,
    project_id: str,
    tenant_id: str,
    version: int,
    signer_id: str,
    role: str,
    attested: bool,
) -> ReportVersion:
    if role != "owner":
        raise Forbidden()
    if not attested:
        raise BadRequest("Attestation checkbox required")

    row = (
        await db.execute(
            select(ReportVersion).where(
                ReportVersion.project_id == project_id,
                ReportVersion.tenant_id == tenant_id,
                ReportVersion.version == version,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFound()
    if row.status != "draft":
        raise Conflict("Report version is not a draft")

    payload = row.payload or {}
    blocking = list(payload.get("blocking") or [])
    if blocking:
        raise BadRequest(f"Sign-off blocked: {len(blocking)} findings still open")

    now = datetime.now(UTC)
    signoff = {
        "signerId": signer_id,
        "attestedAt": now.isoformat().replace("+00:00", "Z"),
        "statement": ATTESTATION,
    }
    payload = {**payload, "status": "signed", "signoff": signoff}
    row.payload = payload
    row.status = "signed"
    row.signer_id = signer_id
    row.attested_at = now
    row.attestation_statement = ATTESTATION
    await db.commit()
    await db.refresh(row)
    return row


def report_out(row: ReportVersion) -> dict[str, Any]:
    return {
        "id": row.id,
        "projectId": row.project_id,
        "version": row.version,
        "status": row.status,
        "payload": row.payload,
        "signerId": row.signer_id,
        "attestedAt": row.attested_at.isoformat().replace("+00:00", "Z")
        if row.attested_at
        else None,
        "createdAt": row.created_at.isoformat().replace("+00:00", "Z")
        if row.created_at
        else None,
    }


def validate_finding_payloads(payloads: list[dict[str, Any]]) -> int:
    """Return schema violation count for eval/report sanity checks."""
    violations = 0
    for raw in payloads:
        try:
            Finding.model_validate(raw)
        except Exception:
            violations += 1
    return violations
