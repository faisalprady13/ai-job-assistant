import { useState } from "react";
import { ChartTooltip, type TipState } from "@/features/sankey/ChartTooltip";

/** Single-series horizontal bars: value label at the tip, per-bar hover tooltip, 4px rounded data end. */
export function HBarChart({ rows, empty = "No data yet." }: { rows: { label: string; n: number }[]; empty?: string }) {
  const [tip, setTip] = useState<TipState | null>(null);
  if (!rows.length || rows.every((r) => !r.n)) return <p className="text-sm text-muted-foreground">{empty}</p>;
  const max = Math.max(...rows.map((r) => r.n), 1);
  return (
    <div className="grid grid-cols-[minmax(110px,38%)_1fr] items-center gap-x-2.5 gap-y-1.5 text-[12.5px]">
      {rows.map((r) => (
        <div key={r.label} className="contents">
          <div className="break-words text-muted-foreground">{r.label}</div>
          <div
            className="relative h-[18px]"
            onPointerMove={(e) => setTip({ x: e.clientX, y: e.clientY, content: <><strong className="block text-[15px]">{r.n.toLocaleString()}</strong><div className="text-muted-foreground">{r.label}</div></> })}
            onPointerLeave={() => setTip(null)}
          >
            <div className="absolute top-0.5 left-0 h-3.5 min-w-0.5 rounded-r bg-[var(--viz-bar)]" style={{ width: `calc((100% - 48px) * ${r.n / max})` }} />
            <span className="absolute top-0 leading-[18px]" style={{ left: `calc((100% - 48px) * ${r.n / max} + 6px)` }}>{r.n.toLocaleString()}</span>
          </div>
        </div>
      ))}
      <ChartTooltip tip={tip} />
    </div>
  );
}
