"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ExternalLink, Eye, Sparkles, TrendingDown, TrendingUp } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { api, post } from "@/lib/api";
import { crore, day, inr, signed, toneOf, when } from "@/lib/format";
import PeerMatrix from "@/components/PeerMatrix";
import PriceChart from "@/components/PriceChart";
import { Badge, Button, Card, cx, DataTable, Empty, ErrorBox, Page, SeverityBadge, Spinner, Stat, Tabs, VerificationBadge } from "@/components/ui";

const RANGES = [{ id: "1", label: "1Y" }, { id: "2", label: "2Y" }, { id: "5", label: "5Y" }] as const;
type Tab = "financials" | "technicals" | "peers" | "news" | "about";

export default function StockPage() {
  const { symbol: raw } = useParams<{ symbol: string }>();
  const symbol = decodeURIComponent(raw).toUpperCase();
  const qc = useQueryClient();
  const [range, setRange] = useState<"1" | "2" | "5">("2");
  const [bb, setBB] = useState(false);
  const [tab, setTab] = useState<Tab>("financials");

  const profile = useQuery({ queryKey: ["stock", symbol], queryFn: () => api(`/stocks/${symbol}`) });
  const hist = useQuery({ queryKey: ["history", symbol, range], queryFn: () => api(`/stocks/${symbol}/history?years=${range}`), enabled: !!profile.data });
  const an = useQuery({ queryKey: ["analysis", symbol], queryFn: () => api(`/stocks/${symbol}/analysis?years=5`), enabled: !!profile.data, staleTime: 600_000 });
  const peers = useQuery({ queryKey: ["peers", symbol], queryFn: () => api(`/stocks/${symbol}/peers`), enabled: tab === "peers", staleTime: 600_000 });
  const events = useQuery({ queryKey: ["events", symbol], queryFn: () => api(`/stocks/${symbol}/events`), enabled: tab === "news" || tab === "about" });
  const watch = useMutation({ mutationFn: () => post("/watchlist", { symbol }), onSuccess: () => qc.invalidateQueries({ queryKey: ["watchlist"] }) });

  if (profile.isLoading) return <Page title={symbol}><Spinner /></Page>;
  if (profile.error) return <Page title={symbol}><ErrorBox error={profile.error} /></Page>;
  const p = profile.data;
  const q = p.quote || {};
  const a = an.data;
  const tech = a?.technicals;
  const fund = a?.fundamentals;
  const T = (id: string) => a?.tables?.[id];

  return (
    <Page
      title={`${p.name}`}
      subtitle={<span className="flex flex-wrap items-center gap-2"><b className="text-ink">NSE: {p.symbol}</b>
        {p.nifty_sector && <Badge>{p.nifty_sector}</Badge>}{p.industry && <Badge>{p.industry}</Badge>}
        {p.sector_index && <Link href={`/analysis/sector/${p.sector_index.slug}`} className="text-accent hover:underline">{p.sector_index.name}</Link>}
        <a href={`https://www.nseindia.com/get-quotes/equity?symbol=${encodeURIComponent(p.symbol)}`} target="_blank" rel="noreferrer" className="inline-flex items-center gap-0.5 text-accent hover:underline">NSE page<ExternalLink className="h-3 w-3" /></a>
      </span>}
      actions={<>
        <Button onClick={() => watch.mutate()} loading={watch.isPending} disabled={watch.isSuccess}><Eye className="h-4 w-4" />{watch.isSuccess ? "On watchlist" : "Add to watchlist"}</Button>
        <Link href="/research" className="inline-flex h-9 items-center gap-1.5 rounded-md border border-accent bg-accent px-3.5 text-sm font-medium text-white hover:bg-accent-strong"><Sparkles className="h-4 w-4" />Deep-dive research</Link>
      </>}
    >
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Stat label={`Last close · ${day(q.date)}`} value={<span className="tnum">{inr(q.close)}</span>} sub={`${signed(q.change_pct)} (${inr(q.change)})`} subTone={toneOf(q.change_pct)} />
        <Stat label="Market cap" value={<span className="tnum">{crore(p.market_cap_cr)}</span>} />
        <Stat label="P/E (computed)" value={<span className="tnum">{fund?.valuation?.pe?.toFixed?.(1) ?? "–"}</span>} sub={fund?.valuation?.eps_basis ? `EPS: ${fund.valuation.eps_basis}` : undefined} />
        <Stat label="ROE (latest FY)" value={<span className="tnum">{fund?.latest?.roe?.value != null ? `${fund.latest.roe.value.toFixed(1)}%` : "–"}</span>} sub={fund?.latest?.roe?.period} />
        <Stat label="RSI (14)" value={<span className="tnum">{tech?.rsi14 ?? "–"}</span>} sub={tech?.trend ? `Trend: ${tech.trend}` : undefined} />
        <Stat label="52-week range" value={<span className="text-base tnum">{inr(tech?.week52?.low, 0)} – {inr(tech?.week52?.high, 0)}</span>}
          sub={tech?.week52 ? `${signed(tech.week52.from_high_pct)} from high` : undefined} />
      </div>

      <Card className="mt-4" title="Price chart (daily, adjusted)" action={
        <div className="flex items-center gap-2">
          <label className="flex items-center gap-1 text-xs text-ink-2"><input type="checkbox" checked={bb} onChange={(e) => setBB(e.target.checked)} />Bollinger</label>
          <div className="inline-flex rounded-md border border-line-2 p-0.5">
            {RANGES.map((r) => <button key={r.id} onClick={() => setRange(r.id)} className={cx("rounded px-2 py-0.5 text-xs", range === r.id ? "bg-accent text-white" : "text-ink-2")}>{r.label}</button>)}
          </div>
        </div>}>
        {hist.isLoading ? <Spinner label="Loading price history…" /> : hist.data?.bars?.length ? <PriceChart bars={hist.data.bars} showBB={bb} /> : <Empty>No price history available.</Empty>}
        {hist.data?.source && <p className="mt-2 text-[11px] text-ink-3">Source: <a className="hover:underline" href={hist.data.source} target="_blank" rel="noreferrer">Yahoo Finance</a>, adjusted for splits and dividends; may be delayed one trading day.</p>}
      </Card>

      {tech?.signals?.length > 0 && (
        <div className="mt-4 flex flex-wrap gap-1.5">
          {tech.signals.map((s: any, i: number) => (
            <Badge key={i} tone={s.tone === "positive" ? "pos" : s.tone === "negative" ? "neg" : s.tone === "caution" ? "warn" : "neutral"}>
              {s.tone === "positive" ? <TrendingUp className="h-3 w-3" /> : s.tone === "negative" ? <TrendingDown className="h-3 w-3" /> : null}{s.text}
            </Badge>
          ))}
        </div>
      )}

      <div className="mt-5">
        <Tabs<Tab> value={tab} onChange={setTab} tabs={[
          { id: "financials", label: "Financials" }, { id: "technicals", label: "Technicals" }, { id: "peers", label: "Peers" },
          { id: "news", label: "News & filings" }, { id: "about", label: "About & shareholding" },
        ]} />
        {an.isLoading && tab !== "news" && tab !== "peers" ? <Spinner label="Computing analysis (first load fetches statements, ~10 s)…" /> : an.error ? <ErrorBox error={an.error} /> : null}

        {tab === "financials" && a && (
          <div className="space-y-4">
            {fund?.data_warnings?.length > 0 && (
              <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
                {fund.data_warnings.map((w: string, i: number) => <div key={i}><AlertTriangle className="mr-1 inline h-3.5 w-3.5" />{w}</div>)}
              </div>
            )}
            {!fund?.available && <Empty>Financial statements are not available for this company from the free data source.</Empty>}
            <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
              {["key_metrics", "valuation"].map((id) => T(id) && <Card key={id} title={T(id).title}><DataTable table={T(id)} /></Card>)}
            </div>
            {["annual_financials", "ratios", "growth", "quarterly", "valuation_crosscheck"].map((id) => T(id) && <Card key={id} title={T(id).title}><DataTable table={T(id)} /></Card>)}
          </div>
        )}

        {tab === "technicals" && a && (
          <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
            {["technical_snapshot", "levels", "returns"].map((id) => T(id) && <Card key={id} title={T(id).title} className={id === "technical_snapshot" ? "xl:row-span-2" : ""}><DataTable table={T(id)} /></Card>)}
            {!tech?.available && <Empty>Not enough price history for indicators.</Empty>}
          </div>
        )}

        {tab === "peers" && (
          <Card title="Peer comparison (largest companies in the same Nifty sector)">
            {peers.isLoading ? <Spinner label="Fetching peer financials (can take 20–40 s the first time)…" /> : peers.error ? <ErrorBox error={peers.error} /> : <PeerMatrix matrix={peers.data} />}
          </Card>
        )}

        {tab === "news" && (
          <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
            <Card title="News (classified)" pad={false}>
              {events.isLoading ? <div className="px-4"><Spinner /></div> : !events.data?.news?.length ? <Empty>No news collected yet for this company. News is gathered for holdings and watchlist names, and during research.</Empty> : (
                <ul className="divide-y divide-line">
                  {events.data.news.map((n: any) => (
                    <li key={n.id} className="px-4 py-2.5">
                      <div className="flex flex-wrap items-center gap-1.5"><SeverityBadge severity={n.severity} /><VerificationBadge v={n.verification} />{n.category && <Badge>{n.category.replace(/_/g, " ")}</Badge>}<span className="ml-auto text-xs text-ink-2">{when(n.last_seen)}</span></div>
                      <Link href={`/news?cluster=${n.id}`} className="mt-1 block text-sm font-medium hover:text-accent">{n.summary || n.title}</Link>
                      {n.why_it_matters && <p className="text-xs text-ink-2">Why it matters: {n.why_it_matters}</p>}
                    </li>
                  ))}
                </ul>
              )}
            </Card>
            <Card title="Exchange filings (NSE)" pad={false}>
              {events.isLoading ? <div className="px-4"><Spinner /></div> : !events.data?.filings?.length ? <Empty>No filings collected in the last 180 days.</Empty> : (
                <ul className="divide-y divide-line">
                  {events.data.filings.map((f: any) => (
                    <li key={f.id} className="px-4 py-2.5 text-sm">
                      <div className="flex items-center gap-2"><Badge>{f.type?.replace(/_/g, " ")}</Badge><span className="ml-auto text-xs text-ink-2">{when(f.published_at)}</span></div>
                      <div className="mt-1">{f.url ? <a href={f.url} target="_blank" rel="noreferrer" className="hover:text-accent">{f.title}</a> : f.title}</div>
                      {f.description && <p className="line-clamp-2 text-xs text-ink-2">{f.description}</p>}
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </div>
        )}

        {tab === "about" && (
          <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
            <Card title="Business">
              <p className="text-sm leading-relaxed">{p.summary || "No description available."}</p>
              {p.website && <a href={p.website} target="_blank" rel="noreferrer" className="mt-2 inline-block text-sm text-accent hover:underline">{p.website}</a>}
              <p className="mt-2 text-xs text-ink-2">ISIN {p.isin}</p>
            </Card>
            <div className="space-y-4">
              {T("shareholding") && <Card title={T("shareholding").title}><DataTable table={T("shareholding")} /></Card>}
              {T("officers") && <Card title={T("officers").title}><DataTable table={T("officers")} /></Card>}
            </div>
          </div>
        )}
      </div>
    </Page>
  );
}
