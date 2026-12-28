import { useState } from "react";
import { ChartTooltip, type TipState } from "@/features/sankey/ChartTooltip";

export function ScoreHistogram({ bins, threshold }: { bins: { bin: string; n: number }[]; threshold: number }) {
  const [tip, setTip] = useState<TipState | null>(null);
  if (!bins.some((b) => b.n)) return <p className="text-sm text-muted-foreground">No jobs scored this week.</p>;
  const max = Math.max(...bins.map((b) => b.n), 1);
  return (
    <div>
      <div className="flex h-[150px] items-end gap-0.5 border-b border-[var(--viz-axis)] pt-4">
        {bins.map((b) => {
          const lo = Number(b.bin.split("–")[0]);
          const h = (b.n / max) * 100;
          return (
            <div key={b.bin} className="relative flex h-full flex-1 flex-col justify-end"
              onPointerMove={(e) => setTip({ x: e.clientX, y: e.clientY, content: <><strong className="block text-[15px]">{b.n} jobs</strong><div className="text-muted-foreground">scored {b.bin}</div></> })}
              onPointerLeave={() => setTip(null)}>
              {b.n > 0 && <span className="absolute w-full text-center text-[11px] text-muted-foreground" style={{ bottom: `calc(${h}% + 2px)` }}>{b.n}</span>}
              <div className="rounded-t" style={{ height: `${h}%`, background: lo + 9 >= threshold ? "var(--viz-r4)" : "var(--viz-bar)" }} />
            </div>
          );
        })}
      </div>
      <div className="flex gap-0.5 text-[10.5px] text-[var(--viz-ink-muted)]">
        {bins.map((b) => <span key={b.bin} className="flex-1 text-center">{b.bin.split("–")[0]}</span>)}
      </div>
      <p className="mt-2 text-xs text-muted-foreground">Darker columns are at or above your threshold ({threshold}).</p>
      <ChartTooltip tip={tip} />
    </div>
  );
}
