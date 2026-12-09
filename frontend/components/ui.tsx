"use client";

import { AlertOctagon, AlertTriangle, CheckCircle2, Info, Loader2, ShieldCheck, Newspaper, HelpCircle } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

export const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");

export function Page({ title, subtitle, actions, children }: { title: string; subtitle?: ReactNode; actions?: ReactNode; children: ReactNode }) {
  return (
    <div className="mx-auto max-w-[1400px] px-4 py-5 sm:px-6 sm:py-6">
      <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
          {subtitle && <p className="mt-0.5 text-sm text-ink-2">{subtitle}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
      {children}
    </div>
  );
}

export function Card({ title, action, children, className, pad = true }: { title?: ReactNode; action?: ReactNode; children: ReactNode; className?: string; pad?: boolean }) {
  return (
    <section className={cx("rounded-lg border border-line bg-surface", className)}>
      {(title || action) && (
        <header className="flex items-center justify-between gap-2 border-b border-line px-4 py-2.5">
          <h2 className="text-sm font-semibold">{title}</h2>
          {action}
        </header>
      )}
      <div className={pad ? "p-4" : ""}>{children}</div>
    </section>
  );
}

type BtnProps = React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "ghost" | "danger"; size?: "sm" | "md"; loading?: boolean };
export function Button({ variant = "secondary", size = "md", loading, className, children, disabled, ...rest }: BtnProps) {
  const v = {
    primary: "bg-accent text-white hover:bg-accent-strong border-accent",
    secondary: "bg-surface text-ink border-line-2 hover:bg-page",
    ghost: "border-transparent text-ink-2 hover:bg-page hover:text-ink",
    danger: "bg-surface text-neg border-line-2 hover:bg-red-50",
  }[variant];
  return (
    <button
      {...rest}
      disabled={disabled || loading}
      className={cx("inline-flex items-center justify-center gap-1.5 rounded-md border font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50",
        size === "sm" ? "h-7 px-2.5 text-xs" : "h-9 px-3.5 text-sm", v, className)}
    >
      {loading && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
      {children}
    </button>
  );
}

export function LinkButton({ href, children, variant = "secondary" }: { href: string; children: ReactNode; variant?: "primary" | "secondary" }) {
  return (
    <Link href={href} className={cx("inline-flex h-9 items-center gap-1.5 rounded-md border px-3.5 text-sm font-medium",
      variant === "primary" ? "border-accent bg-accent text-white hover:bg-accent-strong" : "border-line-2 bg-surface hover:bg-page")}>
      {children}
    </Link>
  );
}

export function Badge({ children, tone = "neutral", className }: { children: ReactNode; tone?: "neutral" | "accent" | "pos" | "neg" | "warn"; className?: string }) {
  const t = {
    neutral: "bg-page text-ink-2 border-line",
    accent: "bg-accent-soft text-accent-strong border-[#cce3fd]",
    pos: "bg-green-50 text-pos border-green-200",
    neg: "bg-red-50 text-neg border-red-200",
    warn: "bg-amber-50 text-amber-800 border-amber-200",
  }[tone];
  return <span className={cx("inline-flex items-center gap-1 whitespace-nowrap rounded border px-1.5 py-0.5 text-[11px] font-medium", t, className)}>{children}</span>;
}

/** Severity is never colour alone: icon + label + colour. */
export function SeverityBadge({ severity }: { severity?: string | null }) {
  if (!severity) return null;
  const m: Record<string, { icon: ReactNode; cls: string; label: string }> = {
    critical: { icon: <AlertOctagon className="h-3 w-3" />, cls: "bg-red-50 text-[#a8282a] border-red-200", label: "Critical" },
    important: { icon: <AlertTriangle className="h-3 w-3" />, cls: "bg-orange-50 text-[#9a4a1f] border-orange-200", label: "Important" },
    informational: { icon: <Info className="h-3 w-3" />, cls: "bg-page text-ink-2 border-line", label: "Informational" },
  };
  const s = m[severity] || m.informational;
  return <span className={cx("inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[11px] font-medium", s.cls)}>{s.icon}{s.label}</span>;
}

export function VerificationBadge({ v }: { v?: string | null }) {
  if (!v) return null;
  const m: Record<string, { icon: ReactNode; label: string; tone: "pos" | "neutral" | "warn" }> = {
    verified: { icon: <ShieldCheck className="h-3 w-3" />, label: "Verified filing", tone: "pos" },
    reported: { icon: <Newspaper className="h-3 w-3" />, label: "Media report", tone: "neutral" },
    unconfirmed: { icon: <HelpCircle className="h-3 w-3" />, label: "Unconfirmed", tone: "warn" },
  };
  const s = m[v] || m.reported;
  return <Badge tone={s.tone}>{s.icon}{s.label}</Badge>;
}

export function StatusDot({ status }: { status: string }) {
  const m: Record<string, string> = { done: "bg-good", ok: "bg-good", running: "bg-accent animate-pulse", queued: "bg-ink-3", failed: "bg-critical", error: "bg-critical" };
  return <span className={cx("inline-block h-2 w-2 rounded-full", m[status] || "bg-ink-3")} />;
}

export function Stat({ label, value, sub, subTone }: { label: string; value: ReactNode; sub?: ReactNode; subTone?: string }) {
  return (
    <div className="rounded-lg border border-line bg-surface px-4 py-3">
      <div className="text-xs text-ink-2">{label}</div>
      <div className="mt-1 text-xl font-semibold">{value}</div>
      {sub !== undefined && <div className={cx("mt-0.5 text-xs tnum", subTone || "text-ink-2")}>{sub}</div>}
    </div>
  );
}

export function Spinner({ label }: { label?: string }) {
  return <div className="flex items-center gap-2 py-6 text-sm text-ink-2"><Loader2 className="h-4 w-4 animate-spin" />{label || "Loading…"}</div>;
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="py-8 text-center text-sm text-ink-2">{children}</div>;
}

export function ErrorBox({ error }: { error: unknown }) {
  if (!error) return null;
  return <div className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-neg">{error instanceof Error ? error.message : String(error)}</div>;
}

export function Progress({ value }: { value: number }) {
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-line">
      <div className="h-full rounded-full bg-accent transition-all" style={{ width: `${Math.max(2, Math.min(100, value))}%` }} />
    </div>
  );
}

export const inputBase = "h-9 rounded-md border border-line-2 bg-surface px-3 text-sm outline-none focus:border-accent focus:ring-2 focus:ring-accent/20";
export const inputCls = `${inputBase} w-full`;

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block text-xs font-medium text-ink-2">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-[11px] text-ink-3">{hint}</span>}
    </label>
  );
}

export function Tabs<T extends string>({ tabs, value, onChange }: { tabs: { id: T; label: ReactNode }[]; value: T; onChange: (v: T) => void }) {
  return (
    <div className="mb-4 flex gap-1 overflow-x-auto overflow-y-hidden border-b border-line">
      {tabs.map((t) => (
        <button key={t.id} onClick={() => onChange(t.id)}
          className={cx("-mb-px shrink-0 whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium", value === t.id ? "border-accent text-ink" : "border-transparent text-ink-2 hover:text-ink")}>
          {t.label}
        </button>
      ))}
    </div>
  );
}

const NUMERIC = /^[-+−–]?\s*₹?\s*[-+]?[\d,]+(\.\d+)?\s*(%|x|cr|lakh cr|L|Cr|pp)?$/;
const isNumericCell = (c: unknown) => c == null || c === "–" || c === "-" || typeof c === "number" || NUMERIC.test(String(c).trim());

/** Plain table for server-built report tables ({columns, rows} of strings). Numeric columns are right-aligned. */
export function DataTable({ table, compact }: { table: { title?: string; columns: string[]; rows: (string | number | null)[][]; note?: string | null }; compact?: boolean }) {
  const numeric = table.columns.map((_, j) => j > 0 && table.rows.length > 0 && table.rows.every((r) => isNumericCell(r[j])));
  return (
    <div className="overflow-x-auto">
      <table className={cx("w-full border-collapse tnum", compact ? "text-xs" : "text-[13px]")}>
        <thead>
          <tr>{table.columns.map((c, i) => (
            <th key={i} className={cx("border-b border-line-2 px-2 py-1.5 font-medium text-ink-2", numeric[i] ? "text-right" : "text-left")}>{c}</th>
          ))}</tr>
        </thead>
        <tbody>
          {table.rows.map((r, i) => (
            <tr key={i} className="hover:bg-page">
              {r.map((cell, j) => (
                <td key={j} className={cx("border-b border-line px-2 py-1.5 align-top", numeric[j] ? "text-right whitespace-nowrap" : "text-left")}>{cell ?? "–"}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {table.note && <p className="mt-1.5 text-[11px] text-ink-2">{table.note}</p>}
    </div>
  );
}

export function Check({ checked, onChange, label, description }: { checked: boolean; onChange: (v: boolean) => void; label: ReactNode; description?: string }) {
  return (
    <label className={cx("flex cursor-pointer items-start gap-2 rounded-md border px-3 py-2 text-sm", checked ? "border-accent bg-accent-soft" : "border-line bg-surface hover:bg-page")}>
      <input type="checkbox" className="mt-0.5 accent-[#257de0]" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span>
        <span className="font-medium">{label}</span>
        {description && <span className="block text-[11px] text-ink-2">{description}</span>}
      </span>
    </label>
  );
}

export function OkIcon() {
  return <CheckCircle2 className="h-4 w-4 text-good" />;
}
