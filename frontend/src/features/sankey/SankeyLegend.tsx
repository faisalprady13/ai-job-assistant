const ITEMS: [string, string, boolean?][] = [
  ["Applied", "applied"], ["Round 1", "r1"], ["Round 2", "r2"], ["Round 3+", "r3"], ["Assessment", "assessment"],
  ["✓ Offer", "offer"], ["✕ Rejected", "rejected"], ["⧗ Ghosted", "ghosted"], ["Still waiting / in progress", "waiting", true],
];

export function SankeyLegend() {
  return (
    <ul aria-label="Legend" className="mb-2 flex flex-wrap gap-x-3.5 gap-y-1.5 text-xs text-muted-foreground">
      {ITEMS.map(([label, role, dashed]) => (
        <li key={label} className="inline-flex items-center gap-1.5">
          <i
            className="inline-block size-3 rounded-[3px]"
            style={dashed ? { border: "1.5px dashed var(--viz-waiting)" } : { background: `var(--viz-${role})` }}
          />
          {label}
        </li>
      ))}
    </ul>
  );
}
