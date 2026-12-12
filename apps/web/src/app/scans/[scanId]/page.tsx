"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { AppHeader } from "@/components/AppHeader";
import { useAuthSession } from "@/hooks/useAuthSession";
import { useReviewSocket } from "@/hooks/useReviewSocket";
import { apiFetch, getApiUrl } from "@/lib/api";
import { getStoredAuthToken } from "@/lib/authToken";
import type { Finding, Scan } from "@/lib/types";

const severityClass: Record<string, string> = {
  critical: "border-l-4 border-l-[var(--critical)] bg-[var(--critical-subtle)]",
  high: "border-l-4 border-l-[var(--high)] bg-[var(--high-subtle)]",
  medium: "border-l-4 border-l-[var(--medium)] bg-[var(--medium-subtle)]",
  low: "border-l-4 border-l-[var(--low)] bg-[var(--low-subtle)]",
  info: "border-l-4 border-l-[var(--border-strong)] bg-[var(--surface-2)]",
};

const sevOrder: Record<string, number> = {
  critical: 0,
  high: 1,
  medium: 2,
  low: 3,
  info: 4,
};

export default function ScanDashboardPage() {
  const params = useParams<{ scanId: string }>();
  const scanId = params.scanId;
  const { ready, isSignedIn } = useAuthSession(true);
  const [scan, setScan] = useState<Scan | null>(null);
  const [findings, setFindings] = useState<Finding[]>([]);
  const [error, setError] = useState<string | null>(null);

  const loadScan = useCallback(async () => {
    const token = getStoredAuthToken();
    if (!token) return;
    const next = await apiFetch<Scan>(`/v1/scans/${scanId}`, { token });
    setScan(next);
    if (next.reviewId && (next.status === "ready" || next.status === "reviewing")) {
      try {
        const list = await apiFetch<Finding[]>(`/v1/reviews/${next.reviewId}/findings`, {
          token,
        });
        setFindings(list);
      } catch {
        // Findings may not exist yet while reviewing.
      }
    }
  }, [scanId]);

  useEffect(() => {
    if (!ready || !isSignedIn) return;
    let cancelled = false;
    (async () => {
      try {
        await loadScan();
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : "Failed to load scan");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [ready, isSignedIn, loadScan]);

  useEffect(() => {
    if (!scan || scan.status === "ready" || scan.status === "failed") return;
    const t = setInterval(() => {
      void loadScan().catch(() => undefined);
    }, 1500);
    return () => clearInterval(t);
  }, [scan, loadScan]);

  const token = getStoredAuthToken();
  const { state: socketState } = useReviewSocket(
    scan?.reviewId && scan.status === "reviewing" ? scan.reviewId : null,
    token,
  );

  useEffect(() => {
    const live = Object.values(socketState.findings);
    if (!live.length) return;
    setFindings((prev) => {
      const map = new Map(prev.map((f) => [f.id, f]));
      for (const f of live) map.set(f.id, f);
      return Array.from(map.values());
    });
  }, [socketState.findings]);

  const sorted = useMemo(() => {
    return [...findings].sort((a, b) => {
      const sa = sevOrder[a.severity] ?? 9;
      const sb = sevOrder[b.severity] ?? 9;
      if (sa !== sb) return sa - sb;
      return (b.confidence?.band === "high" ? 1 : 0) - (a.confidence?.band === "high" ? 1 : 0);
    });
  }, [findings]);

  async function downloadExport(format: "json" | "md") {
    const token = getStoredAuthToken();
    if (!token || !scan) return;
    const res = await fetch(`${getApiUrl()}/v1/scans/${scan.id}/export?format=${format}`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!res.ok) {
      setError(`Export failed (${res.status})`);
      return;
    }
    const blob = await res.blob();
    const href = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = href;
    a.download = `${scan.id}.${format === "md" ? "md" : "json"}`;
    a.click();
    URL.revokeObjectURL(href);
  }

  if (!ready) {
    return <main className="p-8 text-sm text-[var(--text-muted)]">Loading…</main>;
  }

  return (
    <main className="mx-auto min-h-screen max-w-3xl px-6 py-10">
      <AppHeader title="Site scan" />
      {error && <p className="mb-4 text-sm text-[var(--critical)]">{error}</p>}
      {!scan ? (
        <p className="text-sm text-[var(--text-muted)]">Loading scan…</p>
      ) : (
        <div className="flex flex-col gap-8">
          <section className="flex flex-col gap-2">
            <p className="text-sm text-[var(--text-secondary)] break-all">{scan.seedUrl}</p>
            <p className="text-sm">
              Status: <span className="font-medium">{scan.status}</span>
            </p>
            {scan.status === "failed" && (
              <p className="text-sm text-[var(--critical)]">
                {scan.errorMessage || "Scan failed."}
              </p>
            )}
            {scan.score != null && (
              <div className="mt-2">
                <p className="text-5xl font-semibold tracking-tight">{scan.score}</p>
                <p className="text-sm text-[var(--text-secondary)]">Site compliance score</p>
                {scan.scoreBreakdown && (
                  <p className="mt-1 text-xs text-[var(--text-muted)]">
                    −{scan.scoreBreakdown.severityPenalty} severity, −
                    {scan.scoreBreakdown.coveragePenalty} coverage
                    {scan.scoreBreakdown.missingKinds.length
                      ? ` (missing: ${scan.scoreBreakdown.missingKinds.join(", ")})`
                      : ""}
                  </p>
                )}
              </div>
            )}
            <div className="mt-3 flex flex-wrap gap-2">
              {scan.pages.map((p) => (
                <span
                  key={`${p.kind}-${p.url || "missing"}`}
                  className="rounded border border-[var(--border)] px-2 py-1 text-xs"
                >
                  {p.kind}
                  {p.found ? "" : " (missing)"}
                </span>
              ))}
            </div>
            <div className="mt-4 flex flex-wrap gap-3">
              <button
                type="button"
                disabled={scan.status !== "ready"}
                onClick={() => void downloadExport("json")}
                className="rounded-md border border-[var(--border-strong)] px-3 py-2 text-sm disabled:opacity-50"
              >
                Export JSON
              </button>
              <button
                type="button"
                disabled={scan.status !== "ready"}
                onClick={() => void downloadExport("md")}
                className="rounded-md border border-[var(--border-strong)] px-3 py-2 text-sm disabled:opacity-50"
              >
                Export Markdown
              </button>
              {scan.reviewId && (
                <Link
                  href={`/reviews/${scan.reviewId}`}
                  className="rounded-md border border-[var(--border-strong)] px-3 py-2 text-sm"
                >
                  Open live review
                </Link>
              )}
            </div>
          </section>

          <section className="flex flex-col gap-3">
            <h2 className="text-lg font-semibold">Prioritized fixes</h2>
            <p className="text-xs text-[var(--text-muted)]">
              Not legal advice. Only gaps and violations change the score; &quot;partial&quot; items
              are related-text notes from the draft pipeline. Open the live review to accept or
              reject.
            </p>
            {sorted.length === 0 ? (
              <p className="text-sm text-[var(--text-secondary)]">
                {scan.status === "ready"
                  ? "No findings produced for the crawled policies."
                  : "Waiting for findings…"}
              </p>
            ) : (
              sorted.map((f) => (
                <article
                  key={f.id}
                  className={`rounded-md p-4 ${severityClass[f.severity] || severityClass.info}`}
                >
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <h3 className="text-sm font-medium">{f.title}</h3>
                    <span className="text-xs uppercase tracking-wide">
                      {f.kind === "gap" || f.kind === "violation" ? f.severity : f.kind}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-[var(--text-muted)]">
                    {f.framework} · {f.controlRef} · {f.confidence?.band} confidence
                    {f.kind === "gap" || f.kind === "violation" ? " · affects score" : " · note only"}
                  </p>
                  <p className="mt-2 text-sm text-[var(--text-secondary)]">{f.rationale}</p>
                  {f.remediation?.summary ? (
                    <p className="mt-2 text-sm">
                      <span className="font-medium">Fix:</span> {f.remediation.summary}
                    </p>
                  ) : null}
                </article>
              ))
            )}
          </section>
        </div>
      )}
    </main>
  );
}
