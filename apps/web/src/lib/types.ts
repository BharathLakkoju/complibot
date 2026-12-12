export type Severity = "critical" | "high" | "medium" | "low" | "info";
export type ConfidenceBand = "high" | "medium" | "low";
export type FindingStatus = "open" | "accepted" | "rejected" | "edited" | "escalated";

export interface Finding {
  id: string;
  title: string;
  severity: Severity;
  status: FindingStatus;
  version: number;
  framework: string;
  controlRef: string;
  kind: string;
  rationale: string;
  confidence: { band: ConfidenceBand; reason: string; calibrated: boolean };
  citations: Array<{
    documentId: string;
    charStart: number;
    charEnd: number;
    quote: string;
  }>;
  remediation?: { summary: string } | null;
  systemFlags?: string[];
}

export interface Project {
  id: string;
  name: string;
  frameworkCodes: string[];
  mode?: "contract" | "url_scan";
  createdAt: string;
}

export interface Review {
  id: string;
  projectId: string;
  status: string;
  lastSeq: number;
}

export type ScanStatus = "queued" | "crawling" | "reviewing" | "ready" | "failed";
export type DocKind = "privacy" | "terms" | "cookie" | "contract" | "unknown";

export interface ScanPage {
  url: string;
  kind: DocKind;
  title?: string | null;
  statusCode?: number | null;
  documentId?: string | null;
  found: boolean;
}

export interface ScanScoreBreakdown {
  base: number;
  severityPenalty: number;
  coveragePenalty: number;
  missingKinds: string[];
  findingCounts: Record<string, number>;
}

export interface Scan {
  id: string;
  projectId: string;
  reviewId?: string | null;
  seedUrl: string;
  status: ScanStatus;
  pages: ScanPage[];
  score?: number | null;
  scoreBreakdown?: ScanScoreBreakdown | null;
  errorCode?: string | null;
  errorMessage?: string | null;
  createdAt: string;
}
