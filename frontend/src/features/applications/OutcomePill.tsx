import type { Outcome } from "@/api/types";
import { iconOf, outcomeOf } from "./outcome";

/** Colour swatch + icon + label: status never relies on colour alone. */
export function OutcomePill({ outcome }: { outcome: Outcome }) {
  const o = outcomeOf(outcome);
  return (
    <span className="inline-flex items-center gap-1.5 text-xs whitespace-nowrap text-muted-foreground">
      <i
        className="inline-block size-[9px] rounded-full"
        style={o.dashed ? { border: "1.5px dashed var(--viz-waiting)" } : { background: `var(--viz-${o.role})` }}
      />
      {iconOf(outcome)}{o.label}
    </span>
  );
}
