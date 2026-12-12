"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { AppHeader } from "@/components/AppHeader";
import { apiFetch } from "@/lib/api";
import { useAuthSession } from "@/hooks/useAuthSession";

type ReportRow = {
  id: string;
  projectId: string;
  version: number;
  status: string;
  payload: {
    disclaimer?: string;
    executiveSummary?: string;
    blocking?: string[];
    sections?: Array<{
      framework: string;
      findings?: Array<{ id: string; title: string; severity: string; status: string }>;
      emptyMessage?: string | null;
    }>;
    appendixRejected?: unknown[];
    signoff?: { signerId: string; attestedAt: string; statement: string } | null;
    status?: string;
  } | null;
};

export default function ProjectReportPage() {
  const params = useParams<{ projectId: string }>();
  const projectId = params.projectId;
  const { token, ready, user } = useAuthSession(true);
  const [reports, setReports] = useState<ReportRow[]>([]);
  const [current, setCurrent] = useState<ReportRow | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attested, setAttested] = useState(false);
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    if (!token) return;
    const list = await apiFetch<ReportRow[]>(`/v1/projects/${projectId}/reports`, { token });
    setReports(list);
    setCurrent(list[0] ?? null);
  }, [token, projectId]);

  useEffect(() => {
    if (!ready || !token) return;
    refresh().catch((err) => setError(err instanceof Error ? err.message : "Load failed"));
  }, [ready, token, refresh]);

  async function generate() {
    if (!token) return;
    setBusy(true);
    setError(null);
    try {
      const row = await apiFetch<ReportRow>(`/v1/projects/${projectId}/reports`, {
        method: "POST",
        token,
      });
      setCurrent(row);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Generate failed");
    } finally {
      setBusy(false);
    }
  }

  async function signOff(e: FormEvent) {
    e.preventDefault();
    if (!token || !current) return;
    setBusy(true);
    setError(null);
    try {
      const row = await apiFetch<ReportRow>(`/v1/projects/${projectId}/reports/sign-off`, {
        method: "POST",
        token,
        body: JSON.stringify({ attested, version: current.version }),
      });
      setCurrent(row);
      setAttested(false);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign-off failed");
    } finally {
      setBusy(false);
    }
  }

  if (!ready || !token) return null;

  const blocking = current?.payload?.blocking ?? [];
  const canSign = current?.status === "draft" && blocking.length === 0 && Boolean(user);

  return (
    <main className="mx-auto max-w-3xl px-6 py-10">
      <Link href={`/projects/${projectId}`} className="text-sm text-[var(--text-muted)] underline">
        ← Project
      </Link>
      <AppHeader title="Project report" />
      <p className="-mt-4 text-xs text-[var(--text-muted)]">
        JSON report with human-decided findings. PDF export comes later.
      </p>

      <div className="mt-6 flex flex-wrap gap-2">
        <button
          type="button"
          className="rounded bg-[var(--accent)] px-3 py-2 text-sm text-white disabled:opacity-40"
          disabled={busy}
          onClick={generate}
        >
          Generate / refresh draft
        </button>
      </div>

      {error && (
        <p className="mt-4 text-sm text-[var(--critical)]" role="alert">
          {error}
        </p>
      )}

      {reports.length > 1 && (
        <ul className="mt-4 flex flex-wrap gap-2 text-xs">
          {reports.map((r) => (
            <li key={r.id}>
              <button
                type="button"
                className={`rounded border px-2 py-1 ${
                  current?.id === r.id ? "border-[var(--accent)]" : "border-[var(--border)]"
                }`}
                onClick={() => setCurrent(r)}
              >
                v{r.version} · {r.status}
              </button>
            </li>
          ))}
        </ul>
      )}

      {current?.payload && (
        <article className="mt-6 space-y-4 rounded-lg border border-[var(--border)] p-4">
          <header>
            <p className="text-xs uppercase tracking-wide text-[var(--text-muted)]">
              Version {current.version} · {current.status}
              {current.payload.status === "provisional" ? " · DRAFT" : ""}
            </p>
            <p className="mt-2 text-sm text-[var(--text-secondary)]">{current.payload.executiveSummary}</p>
          </header>
          <p className="rounded bg-[var(--surface-2)] p-3 text-xs text-[var(--text-secondary)]">
            {current.payload.disclaimer}
          </p>
          {blocking.length > 0 && (
            <p className="text-sm text-[var(--high)]">
              Sign-off disabled: {blocking.length} finding(s) still need a decision.
            </p>
          )}
          {(current.payload.sections ?? []).map((sec) => (
            <section key={sec.framework}>
              <h2 className="text-sm font-semibold">{sec.framework}</h2>
              {sec.emptyMessage && (
                <p className="mt-1 text-sm text-[var(--text-muted)]">{sec.emptyMessage}</p>
              )}
              <ul className="mt-2 space-y-1">
                {(sec.findings ?? []).map((f) => (
                  <li key={f.id} className="text-sm">
                    <span className="capitalize text-[var(--text-muted)]">{f.severity}</span> — {f.title}
                  </li>
                ))}
              </ul>
            </section>
          ))}
          {current.payload.signoff && (
            <p className="text-xs text-[var(--text-muted)]">
              Signed by {current.payload.signoff.signerId} at {current.payload.signoff.attestedAt}
            </p>
          )}
          {canSign && (
            <form onSubmit={signOff} className="space-y-2 border-t border-[var(--border)] pt-4">
              <label className="flex items-start gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={attested}
                  onChange={(e) => setAttested(e.target.checked)}
                />
                I attest that I have reviewed this report and authorize locking this version.
              </label>
              <button
                type="submit"
                className="rounded bg-[var(--success)] px-3 py-2 text-sm text-white disabled:opacity-40"
                disabled={!attested || busy}
              >
                Sign off (Owner)
              </button>
            </form>
          )}
        </article>
      )}
    </main>
  );
}
