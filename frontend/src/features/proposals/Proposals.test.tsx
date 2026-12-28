import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Proposal } from "@/api/types";
import { resetCsrf } from "@/api/client";
import { Proposals, needsAnswer } from "./Proposals";

const fact: Proposal = { id: 7, week: "2026-W01", type: "add_extra_fact", params: { question: "Do you have work references?", text: "" },
  title: "Answer once", rationale: "2 applications went to manual", status: "open" };
const thr: Proposal = { ...fact, id: 8, type: "set_threshold", params: { value: 75 }, title: "Raise threshold" };

function wrap(ui: React.ReactNode) {
  return <QueryClientProvider client={new QueryClient()}>{ui}</QueryClientProvider>;
}

describe("Proposals", () => {
  afterEach(() => { vi.unstubAllGlobals(); resetCsrf(); });

  it("knows which proposals need the user's answer", () => {
    expect(needsAnswer(fact)).toBe(true);
    expect(needsAnswer(thr)).toBe(false);
  });

  it("keeps Apply disabled until an answer is typed, then posts it with the CSRF token", async () => {
    const fetchMock = vi.fn(async (url: string, _init?: RequestInit) =>
      new Response(JSON.stringify(url === "/api/session" ? { csrf: "tok" } : { ok: true, message: "Added" }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    render(wrap(<Proposals items={[fact]} />));
    const apply = screen.getByRole("button", { name: "Apply" });
    expect(apply).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Your answer"), "Available on request");
    expect(apply).toBeEnabled();
    await userEvent.click(apply);
    const post = fetchMock.mock.calls.find(([u]) => u === "/api/proposals/7/apply")!;
    const init = post[1]!;
    expect((init.headers as Record<string, string>)["X-CSRF-Token"]).toBe("tok");
    expect(JSON.parse(init.body as string)).toEqual({ answer: "Available on request" });
  });

  it("shows an empty state", () => {
    render(wrap(<Proposals items={[]} />));
    expect(screen.getByText("Nothing to change right now.")).toBeInTheDocument();
  });
});
