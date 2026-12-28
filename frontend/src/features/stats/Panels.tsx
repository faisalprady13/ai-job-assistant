import type { EmailEvent, Metrics } from "@/api/types";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { fmtDate } from "@/lib/format";
import { ICON } from "@/features/sankey/layout";
import { HBarChart } from "./HBarChart";

export function ApplyHealth({ m }: { m: Metrics }) {
  const calls = Object.entries(m.llm_calls).map(([k, v]) => `${v} ${k}`).join(" · ") || "0";
  return (
    <>
      <dl className="grid grid-cols-[auto_1fr] gap-x-3.5 gap-y-1 text-sm">
        <dt>Auto-submitted this week</dt><dd className="font-semibold">{m.apply_health.submitted}</dd>
        <dt>Failed submissions</dt><dd className="font-semibold">{m.apply_health.failed}</dd>
        <dt>Claude calls this week</dt><dd className="font-semibold">{calls}</dd>
      </dl>
      <h3 className="mt-4 mb-2 text-sm font-semibold text-muted-foreground">Why applications went to manual (4 weeks)</h3>
      <HBarChart rows={Object.entries(m.apply_health.manual_fallbacks_28d).map(([label, n]) => ({ label, n }))} empty="No manual fallbacks." />
    </>
  );
}

export function BoardsTable({ m }: { m: Metrics }) {
  const boards = m.boards.filter((b) => b.matches || b.fresh).slice(0, 12);
  if (!boards.length) return <p className="text-sm text-muted-foreground">No board activity recorded yet.</p>;
  return (
    <Table>
      <TableHeader><TableRow><TableHead>Board</TableHead><TableHead className="text-right">Fresh jobs</TableHead><TableHead className="text-right">Matches</TableHead></TableRow></TableHeader>
      <TableBody>
        {boards.map((b) => (
          <TableRow key={`${b.kind}/${b.slug}`}>
            <TableCell>{b.slug} <span className="text-muted-foreground">({b.kind})</span></TableCell>
            <TableCell className="text-right tabular-nums">{b.fresh ?? 0}</TableCell>
            <TableCell className="text-right tabular-nums">{b.matches}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

export function EmailsList({ emails, onOpen }: { emails: EmailEvent[]; onOpen: (id: number) => void }) {
  if (!emails.length) return <p className="text-sm text-muted-foreground">No job-related emails yet.</p>;
  return (
    <Table>
      <TableBody>
        {emails.map((e, i) => (
          <TableRow key={i} className={e.app_id ? "cursor-pointer" : undefined} onClick={() => e.app_id && onOpen(e.app_id)}>
            <TableCell className="whitespace-nowrap">{fmtDate(e.received_at)}</TableCell>
            <TableCell className="whitespace-nowrap">{ICON[e.event === "rejection" ? "rejected" : (e.event as keyof typeof ICON)] ?? ""}{e.event.replace("_", " ")}</TableCell>
            <TableCell>
              <div>{e.company} · {e.title}</div>
              <div className="text-muted-foreground">{e.summary}</div>
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
