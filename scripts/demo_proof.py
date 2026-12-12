#!/usr/bin/env python3
"""Prove the demo loop against a real API (+ optional Playwright web origin).

Writes eval/results/demo-proof-{local|public}.json for the /demo-proof dashboard.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def _http_json(
    method: str,
    url: str,
    *,
    token: str | None = None,
    body: dict[str, Any] | None = None,
    timeout: float = 60,
) -> tuple[int, Any]:
    data = None if body is None else json.dumps(body).encode("utf-8")
    headers = {"Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        try:
            parsed = json.loads(raw) if raw else {"detail": raw}
        except json.JSONDecodeError:
            parsed = {"detail": raw}
        return exc.code, parsed
    except urllib.error.URLError as exc:
        # API down is a legitimate proof failure, not an unhandled crash.
        return 0, {"detail": f"unreachable: {exc.reason}"}


def _scenario(name: str, ok: bool, detail: str) -> dict[str, Any]:
    return {"name": name, "ok": ok, "detail": detail}


def _is_loopback(api_base: str) -> bool:
    host = urllib.request.urlparse(api_base).hostname or ""
    return host in {"127.0.0.1", "localhost", "::1"}


def _wait_healthy(api_base: str, *, timeout_s: float = 45) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        status, body = _http_json("GET", f"{api_base.rstrip('/')}/health", timeout=2)
        if status == 200 and (body or {}).get("status") == "ok":
            return True
        time.sleep(0.4)
    return False


def ensure_local_api(api_base: str) -> subprocess.Popen[Any] | None:
    """Start a throwaway local API when nothing is listening on a loopback URL."""
    if not _is_loopback(api_base):
        return None
    if _wait_healthy(api_base, timeout_s=1.5):
        return None

    data_dir = ROOT / ".data"
    data_dir.mkdir(exist_ok=True)
    db_path = data_dir / "complibot-demo-proof.db"
    env = os.environ.copy()
    env.update(
        {
            "PYTHONPATH": f"{ROOT / 'packages' / 'complibot' / 'src'};{ROOT}",
            "DATABASE_URL": f"sqlite+aiosqlite:///{db_path.as_posix()}",
            "INLINE_WORKER": "true",
            "DEV_LOGIN_ENABLED": "true",
            "LLM_PROVIDER": "mock",
            "APP_ENV": "local",
            "SCHEMA_AUTO_CREATE": "true",
            # Skip LocalStack; paste keeps text in Postgres/SQLite and mirrors only when S3 is up.
            "AWS_ENDPOINT_URL": "",
        }
    )
    parsed = urllib.request.urlparse(api_base)
    port = str(parsed.port or 8000)
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "apps.api.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            port,
        ],
        cwd=ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if not _wait_healthy(api_base, timeout_s=45):
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        raise SystemExit(
            f"Started local API on {api_base} but /health never became ready. "
            "Check port conflicts or run `make api` and retry."
        )
    print(f"Started local API pid={proc.pid} at {api_base}", flush=True)
    return proc


def run_api_proof(api_base: str) -> list[dict[str, Any]]:
    scenarios: list[dict[str, Any]] = []
    status, health = _http_json("GET", f"{api_base.rstrip('/')}/health")
    health_ok = status == 200 and (health or {}).get("status") == "ok"
    scenarios.append(_scenario("health", health_ok, str(health)))
    if not health_ok:
        hint = (
            "Start the API (`make api` or pass --ensure-local-api) then retry."
            if status == 0
            else f"status={status}"
        )
        scenarios.append(_scenario("api_reachable", False, hint))
        return scenarios

    email = f"proof_{int(time.time())}@complibot.local"
    password = "password-long-enough"
    status, auth = _http_json(
        "POST",
        f"{api_base}/v1/auth/register",
        body={"email": email, "password": password, "name": "Proof Bot"},
    )
    if status >= 400:
        status, auth = _http_json(
            "POST",
            f"{api_base}/v1/auth/login",
            body={"email": email, "password": password},
        )
    token = (auth or {}).get("accessToken") if isinstance(auth, dict) else None
    scenarios.append(_scenario("register_or_login", bool(token), f"status={status}"))
    if not token:
        return scenarios

    status, project = _http_json(
        "POST",
        f"{api_base}/v1/projects",
        token=token,
        body={"name": "Proof Project", "frameworkCodes": ["GDPR"]},
    )
    project_id = (project or {}).get("id")
    scenarios.append(_scenario("create_project", status == 200 and bool(project_id), str(status)))
    if not project_id:
        return scenarios

    dpa = (ROOT / "data" / "fixtures" / "sample" / "synthetic-dpa.txt").read_text(encoding="utf-8")
    status, doc = _http_json(
        "POST",
        f"{api_base}/v1/projects/{project_id}/documents/paste",
        token=token,
        body={"title": "synthetic-dpa", "text": dpa},
    )
    doc_id = (doc or {}).get("id")
    scenarios.append(_scenario("paste_document", status == 200 and bool(doc_id), str(status)))
    if not doc_id:
        return scenarios

    status, review = _http_json(
        "POST",
        f"{api_base}/v1/projects/{project_id}/reviews",
        token=token,
        body={"documentIds": [doc_id]},
    )
    review_id = (review or {}).get("id")
    scenarios.append(_scenario("start_review", status == 200 and bool(review_id), str(status)))
    if not review_id:
        return scenarios

    findings: list[dict[str, Any]] = []
    deadline = time.time() + 90
    while time.time() < deadline:
        _status, snap = _http_json(
            "GET",
            f"{api_base}/v1/reviews/{review_id}/snapshot",
            token=token,
        )
        findings = list((snap or {}).get("findings") or [])
        if findings:
            break
        time.sleep(1.5)
    cite_ok = True
    for f in findings:
        for c in f.get("citations") or []:
            if not c.get("quote"):
                cite_ok = False
    scenarios.append(
        _scenario(
            "findings_with_citations",
            bool(findings) and cite_ok,
            f"count={len(findings)} cite_ok={cite_ok}",
        )
    )

    # Generate report (may be blocked for sign-off while findings are open).
    status, report = _http_json(
        "POST",
        f"{api_base}/v1/projects/{project_id}/reports",
        token=token,
    )
    payload = (report or {}).get("payload") or {}
    disclaimer_ok = "not legal advice" in str(payload.get("disclaimer", "")).lower()
    scenarios.append(
        _scenario(
            "generate_report_json",
            status == 200 and disclaimer_ok,
            f"status={status} disclaimer={disclaimer_ok}",
        )
    )
    return scenarios


def run_playwright(web_base: str, api_base: str) -> dict[str, Any]:
    env = os.environ.copy()
    env["DEMO_BASE_URL"] = web_base
    env["PLAYWRIGHT_BASE_URL"] = web_base
    env["NEXT_PUBLIC_API_URL"] = api_base
    proc = subprocess.run(
        ["pnpm", "-C", "apps/web", "exec", "playwright", "test", "--reporter=list"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    return {
        "ok": proc.returncode == 0,
        "exitCode": proc.returncode,
        "stdoutTail": (proc.stdout or "")[-2000:],
        "stderrTail": (proc.stderr or "")[-2000:],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Demo proof against a live origin")
    parser.add_argument(
        "--base-url",
        default=os.environ.get("DEMO_BASE_URL", "http://localhost:3000"),
        help="Web origin (Caddy or Next)",
    )
    parser.add_argument(
        "--api-url",
        default=os.environ.get("DEMO_API_URL") or os.environ.get("NEXT_PUBLIC_API_URL"),
        help="API origin; defaults to base-url when omitted (same-origin Caddy)",
    )
    parser.add_argument(
        "--label",
        choices=["local", "public"],
        default="local",
    )
    parser.add_argument(
        "--with-playwright",
        action="store_true",
        help="Also run apps/web Playwright suite against --base-url",
    )
    parser.add_argument(
        "--ensure-local-api",
        action="store_true",
        help="If loopback API is down, start a temporary uvicorn (sqlite + mock LLM)",
    )
    args = parser.parse_args()
    api_url = (args.api_url or args.base_url).rstrip("/")
    web_url = args.base_url.rstrip("/")

    owned_api: subprocess.Popen[Any] | None = None
    try:
        if args.ensure_local_api:
            owned_api = ensure_local_api(api_url)

        scenarios = run_api_proof(api_url)
        playwright: dict[str, Any] | None = None
        if args.with_playwright:
            playwright = run_playwright(web_url, api_url)
            scenarios.append(
                _scenario(
                    "playwright_demo_loop",
                    bool(playwright.get("ok")),
                    f"exit={playwright.get('exitCode')}",
                )
            )

        eval_smoke = ROOT / "eval" / "results" / "local-smoke.json"
        eval_metrics = None
        if eval_smoke.exists():
            try:
                eval_metrics = json.loads(eval_smoke.read_text(encoding="utf-8")).get("metrics")
            except json.JSONDecodeError:
                eval_metrics = None

        sha = "unknown"
        try:
            sha = subprocess.check_output(
                ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True
            ).strip()
        except (subprocess.CalledProcessError, FileNotFoundError):
            pass

        out = {
            "label": args.label,
            "baseUrl": web_url,
            "apiUrl": api_url,
            "gitSha": sha,
            "generatedAt": datetime.now(UTC).isoformat(),
            "scenarios": scenarios,
            "allOk": all(s["ok"] for s in scenarios),
            "evalMetrics": eval_metrics,
            "playwright": playwright,
        }
        results = ROOT / "eval" / "results"
        results.mkdir(parents=True, exist_ok=True)
        path = results / f"demo-proof-{args.label}.json"
        text = json.dumps(out, indent=2) + "\n"
        path.write_text(text, encoding="utf-8")
        # Mirror into the web public folder so /demo-proof can load it on the demo host.
        public_dir = ROOT / "apps" / "web" / "public" / "demo-proof"
        public_dir.mkdir(parents=True, exist_ok=True)
        (public_dir / f"{args.label}.json").write_text(text, encoding="utf-8")
        print(f"Wrote {path} and public mirror allOk={out['allOk']}")
        if not out["allOk"]:
            sys.exit(1)
    finally:
        if owned_api is not None and owned_api.poll() is None:
            owned_api.terminate()
            try:
                owned_api.wait(timeout=8)
            except subprocess.TimeoutExpired:
                owned_api.kill()


if __name__ == "__main__":
    main()
