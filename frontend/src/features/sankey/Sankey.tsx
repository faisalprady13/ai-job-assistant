import { useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import type { Application, SankeyData } from "@/api/types";
import { ChartTooltip, type TipState } from "./ChartTooltip";
import { colorRole, ICON, isDashed, layoutSankey, type LaidOutLink, type LaidOutNode } from "./layout";

interface Props {
  data: SankeyData;
  apps: Application[];
  onSelect: (label: string, appIds: number[]) => void;
}

function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(900);
  useLayoutEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setWidth(Math.round(e.contentRect.width)));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, width] as const;
}

const plural = (n: number) => `${n} application${n === 1 ? "" : "s"}`;

export function Sankey({ data, apps, onSelect }: Props) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const layout = useMemo(() => layoutSankey(data, { width }), [data, width]);
  const [tip, setTip] = useState<TipState | null>(null);
  const [hot, setHot] = useState<string | null>(null); // hovered node id
  const byId = useMemo(() => new Map(apps.map((a) => [a.id, a])), [apps]);

  if (!layout.nodes.length) {
    return (
      <div ref={ref} className="py-12 text-center text-sm text-muted-foreground">
        No applications tracked yet. They appear here once you apply (via the bot or manually) or once Gmail is connected.
      </div>
    );
  }

  const linkTip = (l: LaidOutLink) => {
    const names = l.apps.slice(0, 8).map((id) => byId.get(id)).filter(Boolean)
      .map((a) => `${a!.company ?? "?"} · ${a!.title ?? ""}`);
    return (
      <>
        <strong className="block text-[15px]">{plural(l.value)}</strong>
        <div className="text-muted-foreground">{l.pct}% of “{l.s.label}”</div>
        <div>
          <span className="mr-1.5 inline-block h-[3px] w-3 rounded align-middle" style={{ background: `var(--viz-${colorRole(l.t)})` }} />
          {l.s.label} → {l.t.label}
        </div>
        {names.length > 0 && (
          <ul className="mt-1.5 list-disc pl-4 text-muted-foreground">
            {names.map((n, i) => <li key={i}>{n}</li>)}
          </ul>
        )}
        {l.apps.length > 8 && <div className="text-muted-foreground">+{l.apps.length - 8} more</div>}
      </>
    );
  };
  const nodeTip = (n: LaidOutNode) => (
    <>
      <strong className="block text-[15px]">{plural(n.value)}</strong>
      <div className="text-muted-foreground">{n.label}</div>
      <div className="text-muted-foreground">Click to list them</div>
    </>
  );
  const at = (e: PointerEvent | { clientX: number; clientY: number }, content: TipState["content"]) =>
    setTip({ x: e.clientX, y: e.clientY, content });
  const atElement = (el: Element, content: TipState["content"]) => {
    const r = el.getBoundingClientRect();
    setTip({ x: r.x + r.width / 2, y: r.y, content });
  };
  const activate = (e: KeyboardEvent, fn: () => void) => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fn(); }
  };
  const hl = (l: LaidOutLink) => (hot === null ? undefined : l.s.id === hot || l.t.id === hot ? "on" : "dim");

  return (
    <div ref={ref}>
      <svg
        viewBox={`0 0 ${layout.width} ${layout.height + 10}`}
        className="block h-auto w-full overflow-visible"
        role="img"
        aria-label="Application outcome flow"
      >
        <g>
          {layout.links.map((l) => (
            <path
              key={`${l.source}→${l.target}`}
              d={l.path}
              className="sk-link"
              stroke={`var(--viz-${colorRole(l.t)})`}
              strokeWidth={l.w}
              data-hl={hl(l)}
              tabIndex={0}
              aria-label={`${l.value} from ${l.s.label} to ${l.t.label}`}
              onPointerMove={(e) => at(e, linkTip(l))}
              onPointerLeave={() => setTip(null)}
              onFocus={(e) => atElement(e.currentTarget, linkTip(l))}
              onBlur={() => setTip(null)}
              onClick={() => onSelect(`${l.s.label} → ${l.t.label}`, l.apps)}
              onKeyDown={(e) => activate(e, () => onSelect(`${l.s.label} → ${l.t.label}`, l.apps))}
            />
          ))}
        </g>
        {layout.nodes.map((n) => {
          const first = n.col === 0;
          const role = colorRole(n);
          return (
            <g
              key={n.id}
              className="sk-node"
              tabIndex={0}
              // oxlint-disable-next-line jsx-a11y/prefer-tag-over-role -- SVG can't contain a <button>
              role="button"
              aria-label={`${n.label}: ${plural(n.value)}`}
              onPointerEnter={() => setHot(n.id)}
              onPointerMove={(e) => at(e, nodeTip(n))}
              onPointerLeave={() => { setHot(null); setTip(null); }}
              onFocus={(e) => { setHot(n.id); atElement(e.currentTarget, nodeTip(n)); }}
              onBlur={() => { setHot(null); setTip(null); }}
              onClick={() => onSelect(n.label, n.apps)}
              onKeyDown={(e) => activate(e, () => onSelect(n.label, n.apps))}
            >
              <rect
                x={n.x} y={n.y} width={layout.nodeWidth} height={n.h} rx={3}
                className={isDashed(n.kind) ? "sk-dashed" : undefined}
                fill={isDashed(n.kind) ? undefined : `var(--viz-${role})`}
                style={isDashed(n.kind) ? { stroke: `var(--viz-${role})` } : undefined}
              />
              <text
                x={first ? n.x - 8 : n.x + layout.nodeWidth + 7}
                y={n.y + n.h / 2}
                dominantBaseline="middle"
                textAnchor={first ? "end" : "start"}
              >
                <tspan>{`${ICON[n.kind] ?? ""}${n.label}`}</tspan>
                <tspan className="sk-count">{`  ${n.value}`}</tspan>
              </text>
            </g>
          );
        })}
      </svg>
      <ChartTooltip tip={tip} />
    </div>
  );
}
