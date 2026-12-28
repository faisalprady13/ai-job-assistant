// Pure Sankey layout: columns = steps along each application's path; node height ∝ applications.
// Ported from the validated vanilla dashboard (same ordering, scaling and stacking rules).
import type { NodeKind, SankeyData, SankeyLink, SankeyNode } from "@/api/types";

export const KIND_ORDER: Record<NodeKind, number> = {
  applied: 0, interview: 0, assessment: 1, progress: 2, offer: 3, waiting: 4, rejected: 5, withdrawn: 6, ghosted: 7,
};

export const ICON: Partial<Record<NodeKind, string>> = { offer: "✓ ", rejected: "✕ ", ghosted: "⧗ ", withdrawn: "↩ " };

/** Colour role for a node: interview rounds map onto the ordinal blue ramp r1…r4. */
export function colorRole(node: Pick<SankeyNode, "id" | "kind">): string {
  if (node.kind === "interview") {
    const round = Number(node.id.split(":").pop()) || 1;
    return `r${Math.min(round, 4)}`;
  }
  return node.kind;
}

export const isDashed = (kind: NodeKind) => kind === "waiting" || kind === "progress";

export interface LaidOutNode extends SankeyNode { x: number; y: number; h: number }
export interface LaidOutLink extends SankeyLink { s: LaidOutNode; t: LaidOutNode; w: number; sy: number; ty: number; path: string }
export interface SankeyLayout { width: number; height: number; nodeWidth: number; nodes: LaidOutNode[]; links: LaidOutLink[]; columns: number }

export interface LayoutOptions { width: number; height?: number; nodeWidth?: number; padY?: number; left?: number; right?: number; minNode?: number }

export function layoutSankey(data: SankeyData, opts: LayoutOptions): SankeyLayout {
  const { height = 380, nodeWidth = 14, padY = 22, left = 96, right = 150, minNode = 4 } = opts;
  const width = Math.max(640, opts.width);
  const nodes: LaidOutNode[] = data.nodes.map((n) => ({ ...n, x: 0, y: 0, h: 0 }));
  if (!nodes.length) return { width, height, nodeWidth, nodes: [], links: [], columns: 0 };

  const byId = new Map(nodes.map((n) => [n.id, n]));
  const columns = Math.max(...nodes.map((n) => n.col)) + 1;
  const cols = Array.from({ length: columns }, (_, c) =>
    nodes.filter((n) => n.col === c).sort((a, b) => KIND_ORDER[a.kind] - KIND_ORDER[b.kind] || a.id.localeCompare(b.id)),
  );
  // one scale for every column, so a band keeps its width across the chart
  const ky = Math.min(
    ...cols.filter((c) => c.length).map((c) => (height - padY * (c.length - 1)) / c.reduce((s, n) => s + n.value, 0)),
  );
  const colX = (c: number) => left + c * ((width - left - right - nodeWidth) / Math.max(1, columns - 1));

  cols.forEach((col, c) => {
    const total = col.reduce((s, n) => s + Math.max(minNode, n.value * ky), 0) + padY * (col.length - 1);
    let y = (height - total) / 2;
    for (const n of col) {
      n.x = colX(c);
      n.h = Math.max(minNode, n.value * ky);
      n.y = y;
      y += n.h + padY;
    }
  });

  const links: LaidOutLink[] = data.links.map((l) => {
    const s = byId.get(l.source), t = byId.get(l.target);
    if (!s || !t) throw new Error(`link references unknown node ${l.source} → ${l.target}`);
    return { ...l, s, t, w: Math.max(1.5, l.value * ky), sy: 0, ty: 0, path: "" };
  });
  // stack link ends in target/source order so bands don't cross needlessly
  for (const n of nodes) {
    let out = 0, inn = 0;
    links.filter((l) => l.s === n).sort((a, b) => a.t.y - b.t.y).forEach((l) => { l.sy = n.y + out + l.w / 2; out += l.w; });
    links.filter((l) => l.t === n).sort((a, b) => a.s.y - b.s.y).forEach((l) => { l.ty = n.y + inn + l.w / 2; inn += l.w; });
  }
  for (const l of links) {
    const x0 = l.s.x + nodeWidth, x1 = l.t.x, xm = (x0 + x1) / 2;
    l.path = `M${x0},${l.sy} C${xm},${l.sy} ${xm},${l.ty} ${x1},${l.ty}`;
  }
  return { width, height, nodeWidth, nodes, links, columns };
}
