import type { OutcomeStats } from "@/api/types";
import { pct } from "@/lib/format";

export function KpiTiles({ s }: { s: OutcomeStats }) {
  const tiles: [string, string | number, string][] = [
    ["Applications", s.applications, ""],
    ["Response rate", pct(s.response_rate), `${s.responses} heard back`],
    ["Interview rate", pct(s.interview_rate), `${s.interviews} got an interview`],
    ["Offers", s.offers, s.max_round ? `deepest: round ${s.max_round}` : ""],
    ["Ghosted", s.ghosted, `${s.rejected} rejected · ${s.waiting} open`],
    ["Days to first reply", s.median_days_to_response ?? "—", "median"],
  ];
  return (
    <section aria-label="Key numbers" className="mb-4 grid grid-cols-3 gap-3 lg:grid-cols-6">
      {tiles.map(([k, v, d]) => (
        <div key={k} className="rounded-xl border bg-card px-3.5 py-3">
          <div className="text-xs text-muted-foreground">{k}</div>
          <div className="text-[26px] leading-tight font-semibold">{v}</div>
          <div className="min-h-4 text-[11.5px] text-[var(--viz-ink-muted)]">{d}</div>
        </div>
      ))}
    </section>
  );
}
