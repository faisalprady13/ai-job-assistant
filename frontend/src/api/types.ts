// Mirrors the JSON returned by jobbot/web.py. Keep in sync with the Python handlers.

export type StageKind = "applied" | "interview" | "assessment" | "offer" | "rejected" | "withdrawn" | "ghosted";
export type NodeKind = StageKind | "waiting" | "progress";
export type Outcome = "waiting" | "in_progress" | "offer" | "rejected" | "withdrawn" | "ghosted" | null;

export interface Stage {
  id: number;
  app_id: number;
  kind: StageKind;
  round: number | null;
  label: string | null;
  /** when it was recorded: for interviews, when the invitation arrived */
  at: string;
  /** when the interview takes place, if a time is fixed */
  interview_at?: string | null;
  source: "app" | "email" | "manual" | "rule";
  email_msg_id?: string | null;
}

export interface Application {
  id: number;
  company: string | null;
  title: string | null;
  at: string;
  outcome: Outcome;
  source: "bot" | "manual" | "email" | null;
  track: string | null;
  language: string | null;
  score: number | null;
  ats: string | null;
  job_url: string | null;
  stages: Stage[];
}

export interface SankeyNode { id: string; label: string; kind: NodeKind; col: number; apps: number[]; value: number }
export interface SankeyLink { source: string; target: string; value: number; apps: number[]; pct: number }
export interface SankeyData { nodes: SankeyNode[]; links: SankeyLink[] }

export interface OutcomeStats {
  applications: number;
  responses: number;
  interviews: number;
  assessments: number;
  offers: number;
  rejected: number;
  ghosted: number;
  waiting: number;
  response_rate: number | null;
  interview_rate: number | null;
  median_days_to_response: number | null;
  max_round: number;
}

export interface SankeyResponse { sankey: SankeyData; stats: OutcomeStats; apps: Application[] }

export interface Board {
  kind: string; slug: string; days: number; ok_days: number; fresh: number | null; err: string | null; matches: number;
}
export interface Metrics {
  week: string;
  pipeline: { stage: string; n: number }[];
  filters: { reason: string; n: number }[];
  score_hist: { bin: string; n: number }[];
  boards: Board[];
  apply_health: { submitted: number; failed: number; manual_fallbacks_28d: Record<string, number> };
  llm_calls: Record<string, number>;
}
export interface Report { week: string; created_at: string; metrics: Metrics; narrative: string; code_ideas: string[] }

export interface Proposal {
  id: number;
  week: string;
  type: string;
  params: Record<string, unknown> & { question?: string };
  title: string;
  rationale: string;
  status: "open" | "applied" | "dismissed";
}
export interface Change { id: number; at: string; summary: string; undone: 0 | 1; proposal_id: number }
export interface EmailEvent {
  received_at: string; company: string | null; title: string | null; event: string;
  round_hint: string | null; deadline: string | null; summary: string | null; app_id: number | null;
}
export interface ReportResponse {
  report: Report | null;
  proposals: Proposal[];
  changes: Change[];
  emails: EmailEvent[];
  threshold: number;
  mail_last_sync: string; // JSON-encoded ISO string or "null"
}

export interface AppDetail {
  app: Omit<Application, "stages" | "job_url"> & { url?: string | null };
  stages: Stage[];
  emails: { received_at: string; event: string; subject: string | null; summary: string | null; round_hint: string | null }[];
}

export interface StageInput { kind: Exclude<StageKind, "applied" | "ghosted">; at: string | null; round: number | null }
export interface ActionResult { ok: boolean; message: string }

export interface Filters { range: "all" | "365" | "90" | "28"; track: string; mode: "" | "auto" | "manual"; lang: "" | "en" | "de" }
