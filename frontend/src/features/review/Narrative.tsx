import type { Report } from "@/api/types";

/** Claude's text is shown as plain paragraphs: never rendered as HTML/markdown. */
export function Narrative({ report }: { report: Report | null }) {
  if (!report) return <p className="text-sm text-muted-foreground">No weekly report yet.</p>;
  return (
    <>
      {report.narrative.split(/\n\s*\n/).filter(Boolean).map((p, i) => <p key={i} className="mb-2.5 text-sm">{p}</p>)}
      <h3 className="mt-4 mb-2 text-sm font-semibold text-muted-foreground">Ideas for my code (for a Claude Code session)</h3>
      <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
        {report.code_ideas.map((c, i) => <li key={i}>{c}</li>)}
      </ul>
    </>
  );
}
