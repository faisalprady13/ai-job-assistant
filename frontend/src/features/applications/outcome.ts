import type { Outcome, Stage } from "@/api/types";
import { ICON } from "@/features/sankey/layout";
import { fmtDate, fmtDateTime } from "@/lib/format";

export const OUTCOME: Record<string, { label: string; role: string; dashed?: boolean }> = {
  offer: { label: "Offer", role: "offer" }, rejected: { label: "Rejected", role: "rejected" },
  ghosted: { label: "Ghosted", role: "ghosted" }, withdrawn: { label: "Withdrawn", role: "withdrawn" },
  in_progress: { label: "In progress", role: "r2" }, waiting: { label: "Waiting", role: "waiting", dashed: true },
};
export const outcomeOf = (o: Outcome) => OUTCOME[o ?? "waiting"] ?? OUTCOME.waiting;
export const iconOf = (o: Outcome) => (o ? ICON[o as keyof typeof ICON] ?? "" : "");

export function pathText(stages: Stage[]) {
  const steps = stages.filter((s) => s.kind !== "applied")
    .map((s) => (s.kind === "interview" ? `R${s.round}` : s.kind[0].toUpperCase() + s.kind.slice(1)));
  return steps.join(" → ") || "—";
}
export const stageRole = (s: Pick<Stage, "kind" | "round">) =>
  s.kind === "interview" ? `r${Math.min(s.round ?? 1, 4)}` : s.kind;

const SOURCE = { manual: "edited by you", rule: "no news (rule)", email: "from email", app: "recorded" } as const;

/** Interviews show when they take place; the invitation date is labelled as such, never as the interview date. */
export function stageMeta(s: Stage) {
  if (s.kind !== "interview" || s.source === "manual" && !s.interview_at) return `${fmtDate(s.at)} · ${SOURCE[s.source]}`;
  const when = s.interview_at ? `Interview: ${fmtDateTime(s.interview_at)}` : "Interview time not known yet";
  return `${when} · invited ${fmtDate(s.at)} · ${SOURCE[s.source]}`;
}
