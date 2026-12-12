"""Project report generate, fetch, and Owner sign-off."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from complibot.auth.jwt import AuthUser, current_user
from complibot.auth.roles import require_project_role
from complibot.db.models import ReportVersion
from complibot.db.session import get_db
from complibot.exceptions import NotFound
from complibot.schemas import ApiModel
from complibot.services.reports import generate_draft_report, report_out, sign_off_report

router = APIRouter(prefix="/v1/projects", tags=["reports"])


class SignOffIn(ApiModel):
    attested: bool = False
    version: int


class ReportOut(ApiModel):
    id: str
    project_id: str
    version: int
    status: str
    payload: dict[str, Any] | None = None
    signer_id: str | None = None
    attested_at: str | None = None
    created_at: str | None = None


@router.post("/{project_id}/reports", response_model=ReportOut)
async def create_report(
    project_id: str,
    user: AuthUser = Depends(current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    await require_project_role(project_id, "reviewer", user, db)
    row = await generate_draft_report(db, project_id=project_id, tenant_id=user.tenant_id)
    return report_out(row)


@router.get("/{project_id}/reports", response_model=list[ReportOut])
async def list_reports(
    project_id: str,
    user: AuthUser = Depends(current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    await require_project_role(project_id, "viewer", user, db)
    rows = (
        await db.execute(
            select(ReportVersion)
            .where(
                ReportVersion.project_id == project_id,
                ReportVersion.tenant_id == user.tenant_id,
            )
            .order_by(ReportVersion.version.desc())
        )
    ).scalars().all()
    return [report_out(r) for r in rows]


@router.get("/{project_id}/reports/{version}", response_model=ReportOut)
async def get_report(
    project_id: str,
    version: int,
    user: AuthUser = Depends(current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    await require_project_role(project_id, "viewer", user, db)
    row = (
        await db.execute(
            select(ReportVersion).where(
                ReportVersion.project_id == project_id,
                ReportVersion.tenant_id == user.tenant_id,
                ReportVersion.version == version,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFound()
    return report_out(row)


@router.post("/{project_id}/reports/sign-off", response_model=ReportOut)
async def sign_off(
    project_id: str,
    body: SignOffIn,
    user: AuthUser = Depends(current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    access = await require_project_role(project_id, "owner", user, db)
    row = await sign_off_report(
        db,
        project_id=project_id,
        tenant_id=user.tenant_id,
        version=body.version,
        signer_id=user.id,
        role=access.role,
        attested=body.attested,
    )
    return report_out(row)
