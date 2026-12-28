import { describe, expect, it } from "vitest";
import type { SankeyData } from "@/api/types";
import { colorRole, layoutSankey } from "./layout";

// The user's own example: 5 applied → 3 round 1 · 1 rejected · 1 ghosted → 2 round 2 · 1 rejected → 1 round 3 → offer
const example: SankeyData = {
  nodes: [
    { id: "c0:applied", label: "Applied", kind: "applied", col: 0, apps: [1, 2, 3, 4, 5], value: 5 },
    { id: "c1:interview:1", label: "Round 1", kind: "interview", col: 1, apps: [1, 2, 3], value: 3 },
    { id: "c1:rejected", label: "Rejected", kind: "rejected", col: 1, apps: [4], value: 1 },
    { id: "c1:ghosted", label: "Ghosted", kind: "ghosted", col: 1, apps: [5], value: 1 },
    { id: "c2:interview:2", label: "Round 2", kind: "interview", col: 2, apps: [1, 2], value: 2 },
    { id: "c2:rejected", label: "Rejected", kind: "rejected", col: 2, apps: [3], value: 1 },
    { id: "c3:interview:3", label: "Round 3", kind: "interview", col: 3, apps: [1], value: 1 },
    { id: "c3:rejected", label: "Rejected", kind: "rejected", col: 3, apps: [2], value: 1 },
    { id: "c4:offer", label: "Offer", kind: "offer", col: 4, apps: [1], value: 1 },
  ],
  links: [
    { source: "c0:applied", target: "c1:interview:1", value: 3, apps: [1, 2, 3], pct: 60 },
    { source: "c0:applied", target: "c1:rejected", value: 1, apps: [4], pct: 20 },
    { source: "c0:applied", target: "c1:ghosted", value: 1, apps: [5], pct: 20 },
    { source: "c1:interview:1", target: "c2:interview:2", value: 2, apps: [1, 2], pct: 67 },
    { source: "c1:interview:1", target: "c2:rejected", value: 1, apps: [3], pct: 33 },
    { source: "c2:interview:2", target: "c3:interview:3", value: 1, apps: [1], pct: 50 },
    { source: "c2:interview:2", target: "c3:rejected", value: 1, apps: [2], pct: 50 },
    { source: "c3:interview:3", target: "c4:offer", value: 1, apps: [1], pct: 100 },
  ],
};

describe("layoutSankey", () => {
  const L = layoutSankey(example, { width: 1000 });
  const node = (id: string) => L.nodes.find((n) => n.id === id)!;

  it("places one column per path step", () => {
    expect(L.columns).toBe(5);
    expect(new Set(L.nodes.filter((n) => n.col === 1).map((n) => n.x)).size).toBe(1);
    expect(node("c0:applied").x).toBeLessThan(node("c4:offer").x);
  });

  it("scales node height by applications with one shared scale", () => {
    const ky = node("c0:applied").h / 5;
    expect(node("c1:interview:1").h).toBeCloseTo(3 * ky);
    expect(node("c4:offer").h).toBeCloseTo(Math.max(4, ky));
  });

  it("orders interviews above outcomes and ghosted last", () => {
    const col1 = L.nodes.filter((n) => n.col === 1).sort((a, b) => a.y - b.y).map((n) => n.kind);
    expect(col1).toEqual(["interview", "rejected", "ghosted"]);
  });

  it("keeps bands within their source node and conserves flow", () => {
    const applied = node("c0:applied");
    const out = L.links.filter((l) => l.source === "c0:applied");
    expect(out.reduce((s, l) => s + l.w, 0)).toBeCloseTo(applied.h);
    for (const l of out) {
      expect(l.sy - l.w / 2).toBeGreaterThanOrEqual(applied.y - 1e-6);
      expect(l.sy + l.w / 2).toBeLessThanOrEqual(applied.y + applied.h + 1e-6);
    }
    expect(L.links.every((l) => l.path.startsWith("M"))).toBe(true);
  });

  it("maps interview rounds onto the ordinal ramp and caps at r4", () => {
    expect(colorRole({ id: "c1:interview:1", kind: "interview" })).toBe("r1");
    expect(colorRole({ id: "c6:interview:7", kind: "interview" })).toBe("r4");
    expect(colorRole({ id: "c2:offer", kind: "offer" })).toBe("offer");
  });

  it("returns an empty layout for no data and rejects dangling links", () => {
    expect(layoutSankey({ nodes: [], links: [] }, { width: 800 }).nodes).toHaveLength(0);
    expect(() => layoutSankey({ nodes: example.nodes.slice(0, 1), links: example.links.slice(0, 1) }, { width: 800 })).toThrow();
  });
});
