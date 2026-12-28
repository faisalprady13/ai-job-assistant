import type { Application } from "@/api/types";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { fmtDate } from "@/lib/format";
import { OutcomePill } from "./OutcomePill";
import { pathText } from "./outcome";

const VIA = { bot: "bot", email: "found in email", manual: "manual" } as const;

export function ApplicationsTable({ apps, onOpen }: { apps: Application[]; onOpen: (id: number) => void }) {
  if (!apps.length) return <p className="py-1.5 text-sm text-muted-foreground">None yet.</p>;
  return (
    <Table>
      <TableHeader>
        <TableRow>
          {["Company", "Role", "Applied", "Via", "Path", "Status"].map((h) => <TableHead key={h}>{h}</TableHead>)}
        </TableRow>
      </TableHeader>
      <TableBody>
        {[...apps].reverse().map((a) => (
          <TableRow
            key={a.id}
            tabIndex={0}
            className="cursor-pointer"
            onClick={() => onOpen(a.id)}
            onKeyDown={(e) => e.key === "Enter" && onOpen(a.id)}
          >
            <TableCell className="font-medium">{a.company ?? "?"}</TableCell>
            <TableCell>{a.title}</TableCell>
            <TableCell>{fmtDate(a.at)}</TableCell>
            <TableCell>{VIA[a.source ?? "manual"]}</TableCell>
            <TableCell>{pathText(a.stages)}</TableCell>
            <TableCell><OutcomePill outcome={a.outcome} /></TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
