import type { SankeyData } from "@/api/types";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

/** Same data as the chart, readable without hovering (dataviz: a table view always exists). */
export function SankeyTable({ data }: { data: SankeyData }) {
  const label = new Map(data.nodes.map((n) => [n.id, n.label]));
  return (
    <details className="mt-2.5 text-sm">
      <summary className="cursor-pointer text-muted-foreground">Show as table</summary>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>From</TableHead><TableHead>To</TableHead>
            <TableHead className="text-right">Applications</TableHead><TableHead className="text-right">% of from-stage</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {data.links.map((l) => (
            <TableRow key={`${l.source}→${l.target}`}>
              <TableCell>{label.get(l.source)}</TableCell>
              <TableCell>{label.get(l.target)}</TableCell>
              <TableCell className="text-right tabular-nums">{l.value}</TableCell>
              <TableCell className="text-right tabular-nums">{l.pct}%</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </details>
  );
}
