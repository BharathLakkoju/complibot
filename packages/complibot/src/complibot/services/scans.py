"""URL site-scan orchestration: crawl → documents → review → score → export."""

from __future__ import annotations

import asyncio
import hashlib
import logging
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

import httpx
from complibot.auth.jwt import AuthUser
from complibot.config import Settings, get_settings
from complibot.db.models import Document, FindingRow, Project, ProjectMember, Review, SiteScan
from complibot.db.session import SessionLocal
from complibot.exceptions import AppError, BadRequest, NotFound, ServiceUnavailable
from complibot.ids import new_document_id, new_id, new_project_id, new_review_id, new_scan_id
from complibot.schemas import (
    ScanCreate,
    ScanOut,
    ScanPageOut,
    ScanScoreBreakdown,
)
from complibot.services.aws import maybe_ensure_documents_bucket, put_object_bytes
from complibot.services.queue import dispatch_review_job
from complibot.services.reports import DISCLAIMER
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

REQUIRED_KINDS = ("privacy", "terms", "cookie")
# Only real issues move the score. Mock/LLM "partial" hits mean "related text
# found" and must not be treated as non-compliance (that zeroed enterprise sites).
SCORE_FINDING_KINDS = frozenset({"violation", "gap"})
SEVERITY_WEIGHTS = {
    "critical": 18,
    "high": 10,
    "medium": 5,
    "low": 2,
    "info": 0,
}
COVERAGE_WEIGHTS = {
    "privacy": 20,
    "terms": 15,
    "cookie": 5,
}
MAX_SEVERITY_PENALTY = 70
KIND_FILENAMES = {
    "privacy": "privacy-policy.txt",
    "terms": "terms-of-service.txt",
    "cookie": "cookie-policy.txt",
}


def _normalize_seed_url(raw: str) -> str:
    url = raw.strip()
    if not url:
        raise BadRequest("URL is required.")
    if "://" not in url:
        url = "https://" + url
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise BadRequest("URL must be http or https.")
    if not parsed.netloc:
        raise BadRequest("URL host is required.")
    if len(url) > 2000:
        raise BadRequest("URL is too long.")
    return url


def compute_score(
    *,
    findings: list[dict[str, Any]],
    found_kinds: set[str],
) -> tuple[int, ScanScoreBreakdown]:
    counts: dict[str, int] = {k: 0 for k in SEVERITY_WEIGHTS}
    penalty = 0
    seen_controls: set[tuple[str, str]] = set()
    for payload in findings:
        status = str(payload.get("status") or "open")
        if status not in ("open", "escalated"):
            continue
        kind = str(payload.get("kind") or "").lower()
        if kind not in SCORE_FINDING_KINDS:
            continue
        framework = str(payload.get("framework") or "")
        control = str(payload.get("controlRef") or payload.get("control_ref") or "")
        dedupe_key = (framework, control)
        if control and dedupe_key in seen_controls:
            continue
        if control:
            seen_controls.add(dedupe_key)
        sev = str(payload.get("severity") or "medium").lower()
        if sev not in counts:
            sev = "medium"
        counts[sev] += 1
        penalty += SEVERITY_WEIGHTS.get(sev, 5)

    penalty = min(penalty, MAX_SEVERITY_PENALTY)
    missing = [k for k in REQUIRED_KINDS if k not in found_kinds]
    coverage = sum(COVERAGE_WEIGHTS[k] for k in missing)
    score = max(0, min(100, 100 - penalty - coverage))
    breakdown = ScanScoreBreakdown(
        base=100,
        severity_penalty=penalty,
        coverage_penalty=coverage,
        missing_kinds=missing,
        finding_counts=counts,
    )
    return score, breakdown


def scan_to_out(scan: SiteScan) -> ScanOut:
    pages_raw = scan.pages_json or []
    pages: list[ScanPageOut] = []
    for p in pages_raw:
        if not isinstance(p, dict):
            continue
        kind = str(p.get("kind") or "unknown")
        pages.append(
            ScanPageOut(
                url=str(p.get("url") or ""),
                kind=kind,  # type: ignore[arg-type]
                title=p.get("title"),
                status_code=p.get("statusCode") or p.get("status_code"),
                document_id=p.get("documentId") or p.get("document_id"),
                found=bool(p.get("found", True)),
            )
        )
    breakdown = None
    if scan.score_breakdown:
        breakdown = ScanScoreBreakdown.model_validate(scan.score_breakdown)
    return ScanOut(
        id=scan.id,
        project_id=scan.project_id,
        review_id=scan.review_id,
        seed_url=scan.seed_url,
        status=scan.status,  # type: ignore[arg-type]
        pages=pages,
        score=scan.score,
        score_breakdown=breakdown,
        error_code=scan.error_code,
        error_message=scan.error_message,
        created_at=scan.created_at,
    )


async def call_crawler(
    settings: Settings,
    *,
    seed_url: str,
) -> dict[str, Any]:
    url = settings.crawler_url.rstrip("/") + "/v1/crawl"
    payload = {
        "seedUrl": seed_url,
        "kinds": list(REQUIRED_KINDS),
        "limits": {
            "maxPages": 30,
            "maxBytesPerPage": 1_500_000,
            "timeoutSec": min(45, settings.crawler_timeout_seconds),
        },
    }
    try:
        async with httpx.AsyncClient(timeout=float(settings.crawler_timeout_seconds)) as client:
            res = await client.post(url, json=payload)
    except httpx.HTTPError as exc:
        logger.warning("crawler_unreachable err_type=%s", type(exc).__name__)
        raise ServiceUnavailable("Site crawler is unavailable.") from exc
    if res.status_code >= 500:
        raise ServiceUnavailable("Site crawler failed.")
    if res.status_code >= 400:
        detail = "Crawl request rejected."
        try:
            body = res.json()
            detail = str(body.get("detail") or body.get("error") or detail)
        except Exception:
            pass
        raise BadRequest(detail)
    data = res.json()
    if not isinstance(data, dict):
        raise ServiceUnavailable("Crawler returned an invalid response.")
    return data


async def create_scan(
    db: AsyncSession,
    *,
    user: AuthUser,
    body: ScanCreate,
) -> SiteScan:
    seed_url = _normalize_seed_url(body.url)
    host = urlparse(seed_url).netloc
    project = Project(
        id=new_project_id(),
        tenant_id=user.tenant_id,
        name=f"Site scan: {host}"[:200],
        framework_codes=["GDPR", "SOC2"],
        mode="url_scan",
        created_by=user.id,
        created_at=datetime.now(UTC),
    )
    db.add(project)
    db.add(
        ProjectMember(
            id=new_id("mbr"),
            tenant_id=user.tenant_id,
            project_id=project.id,
            user_id=user.id,
            role="owner",
        )
    )
    scan = SiteScan(
        id=new_scan_id(),
        tenant_id=user.tenant_id,
        project_id=project.id,
        seed_url=seed_url,
        status="queued",
        pages_json=[],
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    db.add(scan)
    await db.commit()
    await db.refresh(scan)
    return scan


async def _persist_crawled_page(
    db: AsyncSession,
    *,
    settings: Settings,
    user_id: str,
    tenant_id: str,
    project_id: str,
    kind: str,
    page_url: str,
    title: str | None,
    text: str,
) -> Document:
    filename = KIND_FILENAMES.get(kind, f"{kind}.txt")
    if title:
        safe = "".join(c if c.isalnum() or c in "-_." else "-" for c in title)[:80]
        if safe:
            filename = f"{safe}.txt"
    doc_id = new_document_id()
    key = f"{tenant_id}/{project_id}/{doc_id}/{filename}"
    data = text.encode("utf-8")
    doc = Document(
        id=doc_id,
        tenant_id=tenant_id,
        project_id=project_id,
        filename=filename[:500],
        mime_type="text/plain",
        s3_key=key,
        sha256=hashlib.sha256(data).hexdigest(),
        status="parsed",
        normalized_text=text,
        page_count=1,
        source_url=page_url[:2000],
        doc_kind=kind,
        uploaded_by=user_id,
        created_at=datetime.now(UTC),
    )
    db.add(doc)
    await db.flush()
    try:
        await maybe_ensure_documents_bucket(settings)
        await put_object_bytes(settings, key, data, "text/plain")
    except ServiceUnavailable:
        logger.warning(
            "scan_s3_mirror_skipped document_id=%s s3_key_len=%s",
            doc_id,
            len(key),
        )
    return doc


async def _mark_scan_failed(
    scan_id: str,
    *,
    code: str,
    message: str,
) -> None:
    async with SessionLocal() as db:
        scan = (
            await db.execute(select(SiteScan).where(SiteScan.id == scan_id))
        ).scalar_one_or_none()
        if scan is None:
            return
        scan.status = "failed"
        scan.error_code = code
        scan.error_message = message[:500]
        scan.updated_at = datetime.now(UTC)
        await db.commit()


async def run_scan_pipeline(scan_id: str, user_id: str) -> None:
    """Background: crawl, ingest, dispatch review, wait, score."""
    settings = get_settings()
    review_id: str | None = None
    try:
        async with SessionLocal() as db:
            scan = (
                await db.execute(select(SiteScan).where(SiteScan.id == scan_id))
            ).scalar_one_or_none()
            if scan is None:
                return
            scan.status = "crawling"
            scan.updated_at = datetime.now(UTC)
            await db.commit()

            crawl = await call_crawler(settings, seed_url=scan.seed_url)
            pages_in = crawl.get("pages") or []
            missing = set(crawl.get("missingKinds") or crawl.get("missing_kinds") or [])
            document_ids: list[str] = []
            pages_out: list[dict[str, Any]] = []

            for page in pages_in:
                if not isinstance(page, dict):
                    continue
                kind = str(page.get("kind") or "").lower()
                if kind not in REQUIRED_KINDS:
                    continue
                text = str(page.get("text") or "").strip()
                page_url = str(page.get("url") or scan.seed_url)
                title = page.get("title")
                status_code = page.get("statusCode") or page.get("status_code")
                if not text:
                    missing.add(kind)
                    pages_out.append(
                        {
                            "url": page_url,
                            "kind": kind,
                            "title": title,
                            "statusCode": status_code,
                            "found": False,
                        }
                    )
                    continue
                doc = await _persist_crawled_page(
                    db,
                    settings=settings,
                    user_id=user_id,
                    tenant_id=scan.tenant_id,
                    project_id=scan.project_id,
                    kind=kind,
                    page_url=page_url,
                    title=title if isinstance(title, str) else None,
                    text=text,
                )
                document_ids.append(doc.id)
                pages_out.append(
                    {
                        "url": page_url,
                        "kind": kind,
                        "title": title,
                        "statusCode": status_code,
                        "documentId": doc.id,
                        "found": True,
                    }
                )
                missing.discard(kind)

            for kind in REQUIRED_KINDS:
                if not any(p.get("kind") == kind for p in pages_out):
                    pages_out.append(
                        {
                            "url": "",
                            "kind": kind,
                            "title": None,
                            "statusCode": None,
                            "found": False,
                        }
                    )

            scan.pages_json = pages_out
            if not document_ids:
                scan.status = "failed"
                scan.error_code = "no_policies"
                scan.error_message = (
                    "Could not find Privacy, Terms, or Cookie policy pages on this site."
                )
                scan.updated_at = datetime.now(UTC)
                await db.commit()
                return

            review = Review(
                id=new_review_id(),
                tenant_id=scan.tenant_id,
                project_id=scan.project_id,
                document_ids=document_ids,
                framework_codes=["GDPR", "SOC2"],
                status="queued",
                last_seq=0,
                created_at=datetime.now(UTC),
            )
            db.add(review)
            scan.review_id = review.id
            scan.status = "reviewing"
            scan.updated_at = datetime.now(UTC)
            await db.commit()
            review_id = review.id
            tenant_id = review.tenant_id
            project_id = review.project_id

        await dispatch_review_job(
            settings,
            {
                "reviewId": review_id,
                "tenantId": tenant_id,
                "projectId": project_id,
            },
        )

        # Prefer awaiting inline worker tasks so SQLite is not locked by our session.
        from complibot.services.queue import _inline_tasks

        pending = list(_inline_tasks)
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

        final_status = "queued"
        for _ in range(60):
            async with SessionLocal() as db:
                row = (
                    await db.execute(select(Review).where(Review.id == review_id))
                ).scalar_one_or_none()
                if row is not None:
                    final_status = row.status
                    if final_status in ("completed", "failed"):
                        break
            await asyncio.sleep(0.25)

        if final_status != "completed":
            await _mark_scan_failed(
                scan_id,
                code="review_failed",
                message="Compliance review did not complete.",
            )
            return

        async with SessionLocal() as db:
            scan = (
                await db.execute(select(SiteScan).where(SiteScan.id == scan_id))
            ).scalar_one_or_none()
            if scan is None:
                return
            await finalize_scan_score(db, scan)
    except AppError as exc:
        await _mark_scan_failed(scan_id, code=exc.code, message=exc.message or "")
        logger.warning("scan_failed scan_id=%s code=%s", scan_id, exc.code)
    except Exception:
        await _mark_scan_failed(
            scan_id, code="internal", message="Unexpected scan failure."
        )
        logger.exception("scan_unexpected_failure scan_id=%s", scan_id)


async def finalize_scan_score(db: AsyncSession, scan: SiteScan) -> SiteScan:
    findings = (
        await db.execute(
            select(FindingRow).where(
                FindingRow.tenant_id == scan.tenant_id,
                FindingRow.project_id == scan.project_id,
            )
        )
    ).scalars().all()
    payloads = [row.payload for row in findings]
    found_kinds = {
        str(p.get("kind"))
        for p in (scan.pages_json or [])
        if isinstance(p, dict) and p.get("found") and p.get("kind")
    }
    # pages use policy kind under "kind"; Document.doc_kind is the same
    score, breakdown = compute_score(findings=payloads, found_kinds=found_kinds)
    scan.score = score
    scan.score_breakdown = breakdown.model_dump(by_alias=True)
    scan.status = "ready"
    scan.updated_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(scan)
    return scan


async def get_scan_for_user(
    db: AsyncSession,
    *,
    scan_id: str,
    user: AuthUser,
) -> SiteScan:
    scan = (
        await db.execute(
            select(SiteScan).where(
                SiteScan.id == scan_id,
                SiteScan.tenant_id == user.tenant_id,
            )
        )
    ).scalar_one_or_none()
    if scan is None:
        raise NotFound()
    member = (
        await db.execute(
            select(ProjectMember).where(
                ProjectMember.project_id == scan.project_id,
                ProjectMember.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if member is None:
        raise NotFound()

    # Lazily finalize if review finished while client was polling.
    if scan.status == "reviewing" and scan.review_id:
        review = (
            await db.execute(select(Review).where(Review.id == scan.review_id))
        ).scalar_one_or_none()
        if review is not None and review.status == "completed":
            scan = await finalize_scan_score(db, scan)
        elif review is not None and review.status == "failed":
            scan.status = "failed"
            scan.error_code = "review_failed"
            scan.error_message = "Compliance review failed."
            scan.updated_at = datetime.now(UTC)
            await db.commit()
            await db.refresh(scan)
    return scan


def build_export_payload(scan: SiteScan, findings: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "scanId": scan.id,
        "seedUrl": scan.seed_url,
        "projectId": scan.project_id,
        "reviewId": scan.review_id,
        "status": scan.status,
        "score": scan.score,
        "scoreBreakdown": scan.score_breakdown,
        "pages": scan.pages_json,
        "findings": findings,
        "disclaimer": DISCLAIMER,
        "generatedAt": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
    }


def render_markdown_export(payload: dict[str, Any]) -> str:
    lines = [
        "# Site scan report",
        "",
        f"- Seed URL: {payload.get('seedUrl')}",
        f"- Score: {payload.get('score')}",
        f"- Status: {payload.get('status')}",
        "",
        "## Pages",
        "",
    ]
    for page in payload.get("pages") or []:
        if not isinstance(page, dict):
            continue
        found = "found" if page.get("found") else "missing"
        lines.append(f"- **{page.get('kind')}** ({found}): {page.get('url') or '—'}")
    lines.extend(["", "## Findings", ""])
    findings = list(payload.get("findings") or [])
    sev_order = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}

    def _key(f: dict[str, Any]) -> tuple[int, float]:
        sev = str(f.get("severity") or "medium")
        conf = f.get("confidence") or {}
        score = float(conf.get("score") or 0) if isinstance(conf, dict) else 0.0
        return (sev_order.get(sev, 9), -score)

    for f in sorted(findings, key=_key):
        rem = f.get("remediation") or {}
        summary = rem.get("summary") if isinstance(rem, dict) else None
        lines.append(
            f"### [{f.get('severity', '?')}] {f.get('title') or f.get('controlRef')}"
        )
        lines.append("")
        lines.append(str(f.get("rationale") or "")[:500])
        if summary:
            lines.append("")
            lines.append(f"**Fix:** {summary}")
        lines.append("")
    lines.extend(["## Disclaimer", "", str(payload.get("disclaimer") or DISCLAIMER), ""])
    return "\n".join(lines)
