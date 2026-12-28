// Tiny fetch wrapper. POSTs carry the per-server-start CSRF token (fetched once from /api/session).

export class ApiError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

let csrf: Promise<string> | null = null;
function token(): Promise<string> {
  csrf ??= getJson<{ csrf: string }>("/api/session").then((s) => s.csrf);
  return csrf;
}

async function parse<T>(res: Response): Promise<T> {
  const body = (await res.json().catch(() => ({}))) as { error?: string };
  if (!res.ok) throw new ApiError(res.status, body.error ?? `HTTP ${res.status}`);
  return body as T;
}

export async function getJson<T>(path: string): Promise<T> {
  return parse<T>(await fetch(path, { headers: { Accept: "application/json" } }));
}

export async function postJson<T>(path: string, body: unknown = {}): Promise<T> {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": await token() },
    body: JSON.stringify(body),
  });
  if (res.status === 403) csrf = null; // server restarted → new token next time
  return parse<T>(res);
}

/** test helper */
export function resetCsrf() {
  csrf = null;
}
