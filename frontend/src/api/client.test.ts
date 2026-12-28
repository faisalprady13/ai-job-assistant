import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, getJson, postJson, resetCsrf } from "./client";

afterEach(() => { vi.unstubAllGlobals(); resetCsrf(); });
const res = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

describe("api client", () => {
  it("surfaces server error messages as ApiError", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => res({ error: "threshold must be 60–85" }, 400)));
    await expect(getJson("/api/x")).rejects.toEqual(new ApiError(400, "threshold must be 60–85"));
  });

  it("fetches the CSRF token once and re-fetches after a 403", async () => {
    let n = 0;
    const f = vi.fn(async (url: string, _init?: RequestInit) => (url === "/api/session" ? res({ csrf: `t${++n}` }) : res({ error: "forbidden" }, 403)));
    vi.stubGlobal("fetch", f);
    await expect(postJson("/api/a")).rejects.toBeInstanceOf(ApiError);
    await expect(postJson("/api/b")).rejects.toBeInstanceOf(ApiError);
    const tokens = f.mock.calls.filter(([u]) => u !== "/api/session").map(([, i]) => ((i!).headers as Record<string, string>)["X-CSRF-Token"]);
    expect(tokens).toEqual(["t1", "t2"]);
  });
});
