import { readFile } from "fs/promises";
import path from "path";
import Link from "next/link";

export const dynamic = "force-dynamic";

type Scenario = { name: string; ok: boolean; detail?: string };
type Proof = {
  label?: string;
  baseUrl?: string;
  apiUrl?: string;
  gitSha?: string;
  generatedAt?: string;
  allOk?: boolean;
  scenarios?: Scenario[];
  evalMetrics?: {
    citationExistence?: number | null;
    f1?: number | null;
    status?: string;
  } | null;
};

async function loadProof(label: "local" | "public"): Promise<Proof | null> {
  const file = path.join(process.cwd(), "public", "demo-proof", `${label}.json`);
  try {
    const raw = await readFile(file, "utf8");
    return JSON.parse(raw) as Proof;
  } catch {
    return null;
  }
}

function ProofCard({ title, proof }: { title: string; proof: Proof | null }) {
  if (!proof) {
    return (
      <section className="rounded-lg border border-[var(--border)] p-4">
        <h2 className="text-sm font-semibold">{title}</h2>
        <p className="mt-2 text-sm text-[var(--text-muted)]">
          No proof artifact yet. Run{" "}
          <code className="text-xs">
            uv run python scripts/demo_proof.py --label{" "}
            {title.toLowerCase().includes("public") ? "public" : "local"}
          </code>
          .
        </p>
      </section>
    );
  }
  return (
    <section className="rounded-lg border border-[var(--border)] p-4">
      <header className="flex items-baseline justify-between gap-2">
        <h2 className="text-sm font-semibold">{title}</h2>
        <span
          className={`text-xs font-medium ${proof.allOk ? "text-[var(--success)]" : "text-[var(--critical)]"}`}
        >
          {proof.allOk ? "PASS" : "FAIL"}
        </span>
      </header>
      <dl className="mt-2 grid gap-1 text-xs text-[var(--text-muted)]">
        <div>
          <dt className="inline">Base URL: </dt>
          <dd className="inline break-all">{proof.baseUrl}</dd>
        </div>
        <div>
          <dt className="inline">API: </dt>
          <dd className="inline break-all">{proof.apiUrl}</dd>
        </div>
        <div>
          <dt className="inline">Git: </dt>
          <dd className="inline">{proof.gitSha}</dd>
        </div>
        <div>
          <dt className="inline">At: </dt>
          <dd className="inline">{proof.generatedAt}</dd>
        </div>
      </dl>
      <ul className="mt-3 space-y-1">
        {(proof.scenarios ?? []).map((s) => (
          <li key={s.name} className="flex items-start justify-between gap-2 text-sm">
            <span>{s.name}</span>
            <span className={s.ok ? "text-[var(--success)]" : "text-[var(--critical)]"}>
              {s.ok ? "ok" : "fail"}
            </span>
          </li>
        ))}
      </ul>
      {proof.evalMetrics && (
        <p className="mt-3 text-xs text-[var(--text-secondary)]">
          Eval smoke: citation existence {proof.evalMetrics.citationExistence ?? "n/a"} · F1{" "}
          {proof.evalMetrics.f1 ?? "n/a"}
        </p>
      )}
    </section>
  );
}

export default async function DemoProofPage() {
  const [local, pub] = await Promise.all([loadProof("local"), loadProof("public")]);

  return (
    <main className="mx-auto max-w-3xl px-6 py-10">
      <Link href="/" className="text-sm text-[var(--text-muted)] underline">
        ← Home
      </Link>
      <h1 className="mt-4 text-2xl font-semibold">Demo proof</h1>
      <p className="mt-2 text-sm text-[var(--text-secondary)]">
        Live checks against real origins (local API and the public EC2 demo). Artifacts come from{" "}
        <code className="text-xs">scripts/demo_proof.py</code>.
      </p>
      <div className="mt-8 grid gap-4">
        <ProofCard title="Local" proof={local} />
        <ProofCard title="Public" proof={pub} />
      </div>
      <p className="mt-8 text-xs text-[var(--text-muted)]">
        This tool provides automated analysis to support review by qualified professionals. It is
        not legal advice.
      </p>
    </main>
  );
}
