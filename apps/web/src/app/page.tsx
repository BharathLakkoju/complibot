"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { useAuthSession } from "@/hooks/useAuthSession";
import { apiFetch } from "@/lib/api";
import { getStoredAuthToken, setStoredAuthToken } from "@/lib/authToken";
import type { Scan } from "@/lib/types";

export default function HomePage() {
  const router = useRouter();
  const { isSignedIn, ready, user } = useAuthSession();
  const [url, setUrl] = useState("");
  const [loading, setLoading] = useState(false);
  const [sampleLoading, setSampleLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function ensureToken(): Promise<string> {
    const existing = getStoredAuthToken();
    if (existing) return existing;
    const login = await apiFetch<{ accessToken: string }>("/v1/auth/dev-login", {
      method: "POST",
      body: JSON.stringify({ email: "demo@complibot.local", name: "Demo Analyst" }),
    });
    setStoredAuthToken(login.accessToken);
    return login.accessToken;
  }

  async function startScan(e: FormEvent) {
    e.preventDefault();
    const seed = url.trim();
    if (!seed) {
      setError("Enter a public website URL to scan.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const token = await ensureToken();
      const scan = await apiFetch<Scan>("/v1/scans", {
        method: "POST",
        token,
        body: JSON.stringify({ url: seed }),
      });
      router.push(`/scans/${scan.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start scan");
    } finally {
      setLoading(false);
    }
  }

  async function trySample() {
    setSampleLoading(true);
    setError(null);
    try {
      const login = await apiFetch<{ accessToken: string }>("/v1/auth/dev-login", {
        method: "POST",
        body: JSON.stringify({ email: "demo@complibot.local", name: "Demo Analyst" }),
      });
      setStoredAuthToken(login.accessToken);
      const project = await apiFetch<{ id: string }>("/v1/projects", {
        method: "POST",
        token: login.accessToken,
        body: JSON.stringify({
          name: "Sample review",
          frameworkCodes: ["GDPR", "SOC2"],
        }),
      });
      const review = await apiFetch<{ id: string }>(`/v1/projects/${project.id}/demo`, {
        method: "POST",
        token: login.accessToken,
      });
      router.push(`/reviews/${review.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start demo");
    } finally {
      setSampleLoading(false);
    }
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-2xl flex-col justify-center gap-8 px-6 py-16">
      <div>
        <h1 className="text-3xl font-semibold tracking-tight">Compliance Review Copilot</h1>
        <p className="mt-2 text-sm">
          <Link href="/demo-proof" className="underline text-[var(--text-muted)]">
            Demo proof dashboard
          </Link>
        </p>
        <p className="mt-3 text-[var(--text-secondary)]">
          Paste a public site URL to crawl Privacy, Terms, and Cookie pages, match GDPR and SOC 2,
          and get a scored fix list. Contract review remains available for uploaded documents.
        </p>
      </div>

      <form onSubmit={startScan} className="flex flex-col gap-3">
        <label className="text-sm font-medium" htmlFor="scan-url">
          Scan a site
        </label>
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            id="scan-url"
            type="url"
            inputMode="url"
            placeholder="https://example.com"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            className="min-w-0 flex-1 rounded-md border border-[var(--border-strong)] bg-[var(--surface)] px-4 py-3 text-sm"
            disabled={loading}
          />
          <button
            type="submit"
            disabled={loading}
            className="inline-flex items-center justify-center rounded-md bg-[var(--accent)] px-5 py-3 text-sm font-medium text-[var(--accent-fg)] hover:bg-[var(--accent-hover)] disabled:opacity-60"
          >
            {loading ? "Starting…" : "Scan"}
          </button>
        </div>
      </form>

      <div
        className="rounded-lg border border-[var(--border)] bg-[var(--surface)] p-4 text-sm text-[var(--text-secondary)]"
        role="note"
      >
        Demo only: use synthetic or public sample contracts and public websites. Don&apos;t upload
        real confidential data.
      </div>

      {ready && isSignedIn && user ? (
        <div className="flex flex-wrap items-center gap-3">
          <p className="text-sm text-[var(--text-secondary)]">Signed in as {user.email}</p>
          <Link
            href="/projects"
            className="text-sm text-[var(--accent-text)] underline"
          >
            Review a contract instead
          </Link>
        </div>
      ) : (
        <div className="flex flex-wrap gap-3">
          <Link
            href="/login"
            className="inline-flex items-center justify-center rounded-md border border-[var(--border-strong)] px-5 py-3 text-sm font-medium"
          >
            Sign in
          </Link>
          <Link
            href="/login?mode=register"
            className="inline-flex items-center justify-center rounded-md border border-[var(--border-strong)] px-5 py-3 text-sm font-medium"
          >
            Create account
          </Link>
          <Link href="/projects" className="self-center text-sm text-[var(--accent-text)] underline">
            Review a contract instead
          </Link>
        </div>
      )}

      <button
        type="button"
        onClick={trySample}
        disabled={sampleLoading}
        className="text-left text-sm text-[var(--accent-text)] underline disabled:opacity-60"
      >
        {sampleLoading ? "Starting sample review…" : "Try sample contract without an account"}
      </button>
      {error && <p className="text-sm text-[var(--critical)]">{error}</p>}
      <p className="text-xs text-[var(--text-muted)]">
        Not legal advice. Findings describe what the reviewed text does or does not address.
      </p>
    </main>
  );
}
