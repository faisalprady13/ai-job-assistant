export const fmtDate = (s?: string | null) =>
  s ? new Date(s).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "—";
export const fmtDateTime = (s: string) =>
  new Date(s).toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
export const pct = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${v}%`);
export const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;
