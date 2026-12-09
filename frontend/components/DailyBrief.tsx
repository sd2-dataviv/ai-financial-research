"use client";

import Link from "next/link";
import { inrCompact, signed, toneOf } from "@/lib/format";
import { Badge, SeverityBadge, VerificationBadge } from "./ui";

const ORDER: Record<string, number> = { critical: 0, important: 1, informational: 2, quiet: 3 };

export default function DailyBrief({ report, compact }: { report: any; compact?: boolean }) {
  const b = report.brief ?? {};
  const companies = [...(b.companies ?? [])].sort((x: any, y: any) => (ORDER[x.status] ?? 9) - (ORDER[y.status] ?? 9));
  const shown = compact ? companies.filter((c: any) => c.status !== "quiet").slice(0, 5) : companies;
  const sc = report.company_status_counts ?? {};
  const p = report.portfolio;

  return (
    <div className="space-y-3">
      <p className="text-[15px] font-medium leading-snug">{b.headline}</p>
      {b.portfolio_comment && <p className="text-sm text-ink-2">{b.portfolio_comment}</p>}
      <div className="flex flex-wrap gap-1.5 text-xs">
        <Badge>{report.companies_monitored ?? 0} companies monitored</Badge>
        {sc.critical > 0 && <Badge tone="neg">{sc.critical} critical</Badge>}
        {sc.important > 0 && <Badge tone="warn">{sc.important} important</Badge>}
        {sc.informational > 0 && <Badge>{sc.informational} informational</Badge>}
        {sc.quiet > 0 && <Badge>{sc.quiet} quiet</Badge>}
        {p && <Badge>Portfolio {inrCompact(p.value)} · day <span className={toneOf(p.day_pnl)}>{signed(p.day_pnl_pct)}</span></Badge>}
      </div>
      {b.error && <p className="text-xs text-neg">AI brief error: {b.error}</p>}

      {shown.length > 0 && (
        <ul className="divide-y divide-line rounded-md border border-line">
          {shown.map((c: any) => (
            <li key={c.symbol} className="px-3 py-2.5">
              <div className="flex flex-wrap items-center gap-2">
                <Link href={`/analysis/${c.symbol}`} className="text-sm font-semibold hover:underline">{c.symbol}</Link>
                <span className="text-xs text-ink-2">{c.name}</span>
                <span className="ml-auto">{c.status === "quiet" ? <Badge>Quiet</Badge> : <SeverityBadge severity={c.status} />}</span>
              </div>
              <p className="mt-1 text-sm">{c.what_changed}</p>
              {c.why_it_matters && <p className="mt-0.5 text-sm text-ink-2"><span className="font-medium text-ink">Why it matters: </span>{c.why_it_matters}</p>}
              {!compact && c.links?.length > 0 && (
                <ul className="mt-1.5 space-y-1">
                  {c.links.map((l: any, i: number) => (
                    <li key={i} className="flex flex-wrap items-center gap-1.5 text-xs">
                      <VerificationBadge v={l.verification} />
                      <a href={l.url} target="_blank" rel="noreferrer" className="text-accent hover:underline">{l.title}</a>
                      {l.publisher && <span className="text-ink-3">· {l.publisher}</span>}
                    </li>
                  ))}
                </ul>
              )}
            </li>
          ))}
        </ul>
      )}
      {compact && companies.length > shown.length && (
        <Link href={`/automation?daily=${report.id}`} className="inline-block text-xs text-accent hover:underline">
          Full brief ({companies.length} companies)
        </Link>
      )}

      {!compact && b.watch_next?.length > 0 && (
        <div>
          <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-ink-2">Watch next</h4>
          <ul className="list-disc space-y-0.5 pl-5 text-sm">{b.watch_next.map((w: string, i: number) => <li key={i}>{w}</li>)}</ul>
        </div>
      )}
      {!compact && report.movers?.length > 0 && (
        <div className="flex flex-wrap gap-1.5 text-xs">
          <span className="text-ink-2">Biggest moves:</span>
          {report.movers.map((m: any) => <Badge key={m.symbol}>{m.symbol} <span className={toneOf(m.change_pct)}>{signed(m.change_pct)}</span></Badge>)}
        </div>
      )}
      {!compact && <p className="text-[11px] text-ink-3">{report.disclaimer}</p>}
    </div>
  );
}
