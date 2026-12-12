"""URL site-scan API."""

from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends, Query
from fastapi.responses import PlainTextResponse, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from complibot.auth.jwt import AuthUser, current_user
from complibot.db.models import FindingRow
from complibot.db.session import get_db
from complibot.schemas import ScanCreate, ScanOut
from complibot.services.scans import (
    build_export_payload,
    create_scan,
    get_scan_for_user,
    render_markdown_export,
    run_scan_pipeline,
    scan_to_out,
)

router = APIRouter(prefix="/v1/scans", tags=["scans"])

_scan_tasks: set[asyncio.Task[None]] = set()


@router.post("", response_model=ScanOut)
async def start_scan(
    body: ScanCreate,
    user: AuthUser = Depends(current_user),
    db: AsyncSession = Depends(get_db),
) -> ScanOut:
    scan = await create_scan(db, user=user, body=body)
    task = asyncio.create_task(run_scan_pipeline(scan.id, user.id))
    _scan_tasks.add(task)
    task.add_done_callback(_scan_tasks.discard)
    return scan_to_out(scan)


@router.get("/{scan_id}", response_model=ScanOut)
async def get_scan(
    scan_id: str,
    user: AuthUser = Depends(current_user),
    db: AsyncSession = Depends(get_db),
) -> ScanOut:
    scan = await get_scan_for_user(db, scan_id=scan_id, user=user)
    return scan_to_out(scan)


@router.get("/{scan_id}/export")
async def export_scan(
    scan_id: str,
    format: str = Query(default="json", pattern="^(json|md)$"),
    user: AuthUser = Depends(current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    scan = await get_scan_for_user(db, scan_id=scan_id, user=user)
    findings = (
        await db.execute(
            select(FindingRow).where(
                FindingRow.tenant_id == scan.tenant_id,
                FindingRow.project_id == scan.project_id,
            )
        )
    ).scalars().all()
    payloads = [row.payload for row in findings]
    export = build_export_payload(scan, payloads)
    if format == "md":
        body = render_markdown_export(export)
        return PlainTextResponse(
            content=body,
            media_type="text/markdown; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{scan.id}.md"',
            },
        )
    raw = json.dumps(export, indent=2)
    return Response(
        content=raw,
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{scan.id}.json"',
        },
    )
