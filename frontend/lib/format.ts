const ok = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
export const DASH = "–";

/** Indian digit grouping: 1234567.8 -> 12,34,567.8 */
export function indian(v: number | null | undefined, decimals = 0): string {
  if (!ok(v)) return DASH;
  return v.toLocaleString("en-IN", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
}

export const inr = (v: number | null | undefined, decimals = 2) => (ok(v) ? `${v < 0 ? "-" : ""}₹${indian(Math.abs(v), decimals)}` : DASH);

/** Compact rupees for big portfolio values: ₹12.4 L, ₹3.2 Cr */
export function inrCompact(v: number | null | undefined): string {
  if (!ok(v)) return DASH;
  const a = Math.abs(v);
  const sign = v < 0 ? "-" : "";
  if (a >= 1e7) return `${sign}₹${(a / 1e7).toFixed(2)} Cr`;
  if (a >= 1e5) return `${sign}₹${(a / 1e5).toFixed(2)} L`;
  return inr(v, 0);
}

export const crore = (v: number | null | undefined) =>
  ok(v) ? `${v < 0 ? "-" : ""}₹${Math.abs(v) >= 1e5 ? `${(Math.abs(v) / 1e5).toFixed(2)} lakh cr` : `${indian(Math.abs(v), 0)} cr`}` : DASH;
export const pct = (v: number | null | undefined, d = 1) => (ok(v) ? `${v.toFixed(d)}%` : DASH);
export const signed = (v: number | null | undefined, d = 2) => (ok(v) ? `${v > 0 ? "+" : ""}${v.toFixed(d)}%` : DASH);
export const times = (v: number | null | undefined, d = 2) => (ok(v) ? `${v.toFixed(d)}x` : DASH);
export const num = (v: number | null | undefined, d = 2) => (ok(v) ? v.toFixed(d) : DASH);

export function when(iso?: string | null): string {
  if (!iso) return DASH;
  const d = new Date(iso);
  return d.toLocaleString("en-IN", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
}

export function day(iso?: string | null): string {
  if (!iso) return DASH;
  return new Date(iso).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });
}

export function ago(iso?: string | null): string {
  if (!iso) return DASH;
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return `${Math.floor(s / 86400)} d ago`;
}

export const toneOf = (v: number | null | undefined) => (!ok(v) || v === 0 ? "text-ink-2" : v > 0 ? "text-pos" : "text-neg");

/** Alert titles are stored as "SYMBOL: text"; drop the prefix where the symbol is shown separately. */
export const stripSym = (title: string, symbol?: string | null) =>
  symbol && title?.startsWith(`${symbol}: `) ? title.slice(symbol.length + 2) : title;
