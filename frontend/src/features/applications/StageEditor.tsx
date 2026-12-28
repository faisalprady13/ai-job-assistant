import { useState } from "react";
import { X } from "lucide-react";
import type { Stage, StageInput } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

const KINDS: [StageInput["kind"], string][] = [
  ["interview", "Interview round"], ["assessment", "Assessment / task"], ["offer", "Offer"],
  ["rejected", "Rejected"], ["withdrawn", "Withdrawn"],
];
type Row = StageInput & { key: number };
let nextKey = 1;

export function toRows(stages: Stage[]): Row[] {
  return stages
    .filter((s): s is Stage & { kind: StageInput["kind"] } => s.kind !== "applied" && s.kind !== "ghosted")
    .map((s) => ({ key: nextKey++, kind: s.kind, at: s.at.slice(0, 10), round: s.round }));
}

/** Rows sorted by date (undated last) → the payload POST /api/applications/:id/stages expects. */
export function toPayload(rows: Row[]): StageInput[] {
  return rows
    .map(({ kind, at, round }) => ({ kind, at: at || null, round: kind === "interview" ? round ?? null : null }))
    .sort((a, b) => ((a.at ?? "9") < (b.at ?? "9") ? -1 : 1));
}

interface Props { initial: Stage[]; saving: boolean; onSave: (stages: StageInput[]) => void }

export function StageEditor({ initial, saving, onSave }: Props) {
  const [rows, setRows] = useState<Row[]>(() => toRows(initial));
  const update = (key: number, patch: Partial<Row>) => setRows((r) => r.map((x) => (x.key === key ? { ...x, ...patch } : x)));

  return (
    <div>
      <ul className="space-y-1.5" aria-label="Steps after Applied">
        {rows.map((r, i) => (
          <li key={r.key} className="grid grid-cols-[1fr_130px_64px_32px] items-center gap-1.5">
            <select
              aria-label={`Step ${i + 1} type`}
              className="h-9 rounded-md border border-input bg-card px-2 text-sm"
              value={r.kind}
              onChange={(e) => update(r.key, { kind: e.target.value as Row["kind"] })}
            >
              {KINDS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
            <Input aria-label={`Step ${i + 1} date`} type="date" value={r.at ?? ""} onChange={(e) => update(r.key, { at: e.target.value })} />
            <Input
              aria-label={`Step ${i + 1} round`} type="number" min={1} max={9} placeholder="round"
              disabled={r.kind !== "interview"} value={r.round ?? ""}
              onChange={(e) => update(r.key, { round: e.target.value ? Number(e.target.value) : null })}
            />
            <Button variant="ghost" size="icon" aria-label={`Remove step ${i + 1}`} onClick={() => setRows((x) => x.filter((y) => y.key !== r.key))}>
              <X />
            </Button>
          </li>
        ))}
      </ul>
      <div className="mt-2 flex gap-2">
        <Button variant="outline" size="sm" onClick={() => setRows((x) => [...x, { key: nextKey++, kind: "interview", at: null, round: null }])}>
          + Add step
        </Button>
        <Button size="sm" disabled={saving} onClick={() => onSave(toPayload(rows))}>
          {saving ? "Saving…" : "Save path"}
        </Button>
      </div>
    </div>
  );
}
