export const fmtDate = (s?: string | null) =>
  s ? new Date(s).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "—";
export const pct = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${v}%`);
export const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;
