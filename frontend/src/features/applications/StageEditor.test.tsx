import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { Stage } from "@/api/types";
import { StageEditor, toPayload, toRows } from "./StageEditor";

const st = (p: Partial<Stage>): Stage => ({ id: 1, app_id: 1, kind: "applied", round: 0, label: null, at: "2026-12-01T12:00:00+00:00", source: "app", ...p });
const stages = [st({ id: 1 }), st({ id: 2, kind: "interview", round: 1, at: "2026-12-05T12:00:00+00:00", source: "email" }),
  st({ id: 3, kind: "ghosted", at: "2027-03-01T12:00:00+00:00", source: "rule" })];

describe("StageEditor", () => {
  it("drops applied/ghosted (they're implicit) and keeps editable steps", () => {
    expect(toRows(stages).map((r) => r.kind)).toEqual(["interview"]);
  });

  it("sorts the payload by date and clears round on non-interviews", () => {
    const rows = [
      { key: 1, kind: "rejected" as const, at: "2026-12-20", round: 3 },
      { key: 2, kind: "interview" as const, at: "2026-12-05", round: 1 },
      { key: 3, kind: "offer" as const, at: null, round: null },
    ];
    expect(toPayload(rows)).toEqual([
      { kind: "interview", at: "2026-12-05", round: 1 },
      { kind: "rejected", at: "2026-12-20", round: null },
      { kind: "offer", at: null, round: null },
    ]);
  });

  it("adds, removes and saves steps", async () => {
    const onSave = vi.fn();
    render(<StageEditor initial={stages} saving={false} onSave={onSave} />);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "+ Add step" }));
    await user.selectOptions(screen.getByLabelText("Step 2 type"), "rejected");
    await user.type(screen.getByLabelText("Step 2 date"), "2026-12-10");
    await user.click(screen.getByRole("button", { name: "Save path" }));
    expect(onSave).toHaveBeenLastCalledWith([
      { kind: "interview", at: "2026-12-05", round: 1 },
      { kind: "rejected", at: "2026-12-10", round: null },
    ]);
    await user.click(screen.getByRole("button", { name: "Remove step 1" }));
    await user.click(screen.getByRole("button", { name: "Save path" }));
    expect(onSave).toHaveBeenLastCalledWith([{ kind: "rejected", at: "2026-12-10", round: null }]);
  });
});
