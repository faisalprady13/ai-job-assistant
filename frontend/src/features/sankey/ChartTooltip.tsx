// Floating tooltip for SVG marks. Value leads, label follows (dataviz rule). Text only, never HTML.
import type { ReactNode } from "react";

export interface TipState { x: number; y: number; content: ReactNode }

export function ChartTooltip({ tip }: { tip: TipState | null }) {
  if (!tip) return null;
  const left = Math.min(tip.x + 14, window.innerWidth - 320);
  const top = Math.min(tip.y + 14, window.innerHeight - 220);
  return (
    <div
      role="tooltip"
      className="pointer-events-none fixed z-50 max-w-[300px] rounded-lg border bg-popover px-3 py-2 text-[12.5px] text-popover-foreground shadow-lg"
      style={{ left, top }}
    >
      {tip.content}
    </div>
  );
}
