"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Sparkles } from "lucide-react";
import Link from "next/link";
import { api } from "@/lib/api";
import { ago, stripSym, day, indian, inrCompact, signed, toneOf } from "@/lib/format";
import { Badge, Card, Empty, LinkButton, Page, Progress, SeverityBadge, Spinner, Stat, StatusDot } from "@/components/ui";
import ChangeBars from "@/components/ChangeBars";
import DailyBrief from "@/components/DailyBrief";

export default function Dashboard() {
  const dash = useQuery({ queryKey: ["dashboard"], queryFn: () => api("/dashboard"), refetchInterval: 30_000 });
  const market = useQuery({ queryKey: ["market"], queryFn: () => api("/market/overview"), staleTime: 300_000 });
  const port = useQuery({ queryKey: ["portfolio"], queryFn: () => api("/portfolio"), staleTime: 120_000 });
  const brief = useQuery({ queryKey: ["daily", "latest"], queryFn: () => api("/daily-reports/latest") });

  const d = dash.data;
  const t = port.data?.totals;
  const idx = market.data?.indices ?? [];

  return (
    <Page title="Dashboard" subtitle="Market snapshot, portfolio and today's intelligence. Prices are end-of-day or delayed."
      actions={<LinkButton href="/research" variant="primary"><Sparkles className="h-4 w-4" />New research</LinkButton>}>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        {idx.map((i: any) => (
          <Stat key={i.ticker} label={i.name} value={<span className="tnum">{indian(i.close, 2)}</span>}
            sub={`${signed(i.change_pct)} · ${day(i.date)}`} subTone={toneOf(i.change_pct)} />
        ))}
        {market.isLoading && <Stat label="Nifty 50" value="…" />}
        <Stat label="Portfolio value" value={<span className="tnum">{t?.positions ? inrCompact(t.value) : "–"}</span>}
          sub={t?.positions ? `Day ${signed(t.day_pnl_pct)} (${inrCompact(t.day_pnl)})` : "No holdings yet"} subTone={toneOf(t?.day_pnl)} />
        <Stat label="Unrealised P&L" value={<span className={`tnum ${toneOf(t?.pnl)}`}>{t?.positions ? inrCompact(t.pnl) : "–"}</span>}
          sub={t?.positions ? `${signed(t.pnl_pct)} on cost ${inrCompact(t.cost)}` : undefined} />
        <Stat label="Alerts (24 h)" value={<span className="tnum">{d ? d.alerts_24h.critical + d.alerts_24h.important + d.alerts_24h.informational : "…"}</span>}
          sub={d ? `${d.alerts_24h.critical} critical · ${d.alerts_24h.important} important` : undefined}
          subTone={d?.alerts_24h.critical ? "text-neg" : undefined} />
      </div>

      <div className="mt-4 grid grid-cols-1 gap-4 xl:grid-cols-3">
        <div className="space-y-4 xl:col-span-2">
          <Card title="Latest intelligence brief" action={brief.data && <span className="text-xs text-ink-2">{day(brief.data.date)} · {ago(brief.data.created_at)}</span>}>
            {brief.isLoading ? <Spinner /> : brief.data ? <DailyBrief report={brief.data} compact /> :
              <Empty>No brief yet. It is written each evening at 19:00 IST, or run the <Link className="text-accent underline" href="/automation">Evening stage</Link> now.</Empty>}
          </Card>

          <Card title="Recent alerts" action={<Link href="/news?tab=alerts" className="text-xs text-accent hover:underline">All alerts</Link>} pad={false}>
            {!d ? <div className="px-4"><Spinner /></div> : d.recent_alerts.length === 0 ? <Empty>No alerts yet.</Empty> : (
              <ul className="divide-y divide-line">
                {d.recent_alerts.map((a: any) => (
                  <li key={a.id} className="flex items-start gap-3 px-4 py-2.5">
                    <SeverityBadge severity={a.severity} />
                    <div className="min-w-0 flex-1">
                      <div className="text-sm">{a.symbol && <Link href={`/analysis/${a.symbol}`} className="mr-1.5 font-semibold hover:underline">{a.symbol}</Link>}{stripSym(a.title, a.symbol)}</div>
                      {a.links?.[0]?.url && <a href={a.links[0].url} target="_blank" rel="noreferrer" className="text-xs text-accent hover:underline">Source</a>}
                    </div>
                    <span className="shrink-0 text-xs text-ink-2">{ago(a.created_at)}</span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>

        <div className="space-y-4">
          <Card title="Sector indices (day change)">
            {market.isLoading ? <Spinner /> : market.error ? <Empty>Market data unavailable.</Empty> :
              <ChangeBars rows={(market.data?.sectors ?? []).map((s: any) => ({ label: s.name, value: s.change_pct }))} />}
          </Card>

          <Card title="Research jobs" action={<Link href="/research" className="text-xs text-accent hover:underline">Open</Link>} pad={false}>
            {!d ? <div className="px-4"><Spinner /></div> : d.recent_jobs.length === 0 ? <Empty>No research yet.</Empty> : (
              <ul className="divide-y divide-line">
                {d.recent_jobs.map((j: any) => (
                  <li key={j.id} className="px-4 py-2.5">
                    <div className="flex items-center gap-2 text-sm">
                      <StatusDot status={j.status} />
                      <span className="flex-1 truncate">{j.title}</span>
                      {j.report_id && j.status === "done" && <Link href={`/reports/${j.report_id}`} className="text-accent"><ArrowRight className="h-4 w-4" /></Link>}
                    </div>
                    {j.status === "running" || j.status === "queued" ? (
                      <div className="mt-1.5"><Progress value={j.progress} /><div className="mt-1 text-[11px] text-ink-2">{j.stage}</div></div>
                    ) : <div className="mt-0.5 text-[11px] text-ink-2">{ago(j.created_at)}</div>}
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card title="Tracking">
            <div className="flex gap-2 text-sm">
              <Badge>{d?.holdings ?? 0} holdings</Badge>
              <Badge>{d?.watchlist ?? 0} on watchlist</Badge>
            </div>
          </Card>
        </div>
      </div>
    </Page>
  );
}
