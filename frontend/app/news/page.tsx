"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, ExternalLink } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { api, post } from "@/lib/api";
import { ago, stripSym, when } from "@/lib/format";
import { Badge, Button, Card, cx, Empty, inputBase, inputCls, Page, SeverityBadge, Spinner, Tabs, VerificationBadge } from "@/components/ui";

type Tab = "clusters" | "filings" | "alerts";
const CATEGORIES = ["business_performance", "management", "financial_distress", "legal_regulatory", "operations", "competition",
  "government_policy", "corporate_action", "market_sentiment", "other"];
const label = (s: string) => s.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());

export default function NewsPage() {
  return <Suspense fallback={<Page title="News Intelligence"><Spinner /></Page>}><News /></Suspense>;
}

function News() {
  const sp = useSearchParams();
  const [tab, setTab] = useState<Tab>((sp.get("tab") as Tab) || "clusters");
  return (
    <Page title="News Intelligence" subtitle="News grouped into events, classified by importance and how well it is verified. Exchange filings count as verified.">
      <Tabs<Tab> value={tab} onChange={setTab} tabs={[{ id: "clusters", label: "Events" }, { id: "filings", label: "Exchange filings" }, { id: "alerts", label: "Alerts" }]} />
      {tab === "clusters" && <Clusters focus={sp.get("cluster")} />}
      {tab === "filings" && <Filings />}
      {tab === "alerts" && <Alerts />}
    </Page>
  );
}

function Clusters({ focus }: { focus: string | null }) {
  const [days, setDays] = useState(7);
  const [severity, setSeverity] = useState("");
  const [verification, setVerification] = useState("");
  const [category, setCategory] = useState("");
  const [symbol, setSymbol] = useState("");
  const qs = new URLSearchParams({ days: String(days) });
  if (severity) qs.set("severity", severity);
  if (verification) qs.set("verification", verification);
  if (category) qs.set("category", category);
  if (symbol.trim()) qs.set("symbol", symbol.trim());
  const q = useQuery({ queryKey: ["news", qs.toString()], queryFn: () => api(`/news?${qs}`), refetchInterval: 120_000 });

  return (
    <>
      <div className="mb-3 flex flex-wrap gap-2">
        <select className={cx(inputBase, "w-auto")} value={days} onChange={(e) => setDays(Number(e.target.value))}>
          {[1, 3, 7, 30].map((d) => <option key={d} value={d}>Last {d} day{d > 1 ? "s" : ""}</option>)}
        </select>
        <select className={cx(inputBase, "w-auto")} value={severity} onChange={(e) => setSeverity(e.target.value)}>
          <option value="">All severities</option><option value="critical">Critical</option><option value="important">Important</option>
          <option value="critical,important">Critical + important</option><option value="informational">Informational</option>
        </select>
        <select className={cx(inputBase, "w-auto")} value={verification} onChange={(e) => setVerification(e.target.value)}>
          <option value="">Any verification</option><option value="verified">Verified filing</option><option value="reported">Media report</option><option value="unconfirmed">Unconfirmed / rumour</option>
        </select>
        <select className={cx(inputBase, "w-auto")} value={category} onChange={(e) => setCategory(e.target.value)}>
          <option value="">All categories</option>{CATEGORIES.map((c) => <option key={c} value={c}>{label(c)}</option>)}
        </select>
        <input className={cx(inputBase, "w-36")} placeholder="Symbol" value={symbol} onChange={(e) => setSymbol(e.target.value.toUpperCase())} />
      </div>
      <Card pad={false}>
        {q.isLoading ? <div className="px-4"><Spinner /></div> : !q.data?.length ? <Empty>No events match. News is collected hourly for holdings, watchlist and sectors; run the News stage on the Automation page to collect now.</Empty> : (
          <ul className="divide-y divide-line">{q.data.map((c: any) => <ClusterRow key={c.id} c={c} open={String(c.id) === focus} />)}</ul>
        )}
      </Card>
    </>
  );
}

function ClusterRow({ c, open: initial }: { c: any; open: boolean }) {
  const [open, setOpen] = useState(initial);
  useEffect(() => { if (initial) document.getElementById(`c${c.id}`)?.scrollIntoView({ block: "center" }); }, [initial, c.id]);
  return (
    <li id={`c${c.id}`} className={cx("px-4 py-3", initial && "bg-accent-soft")}>
      <div className="flex flex-wrap items-center gap-1.5">
        {c.classified ? <><SeverityBadge severity={c.severity} /><VerificationBadge v={c.verification} />{c.category && <Badge>{label(c.category)}</Badge>}</> : <Badge>Awaiting classification</Badge>}
        {c.symbols?.map((s: string) => <Link key={s} href={`/analysis/${s}`} className="rounded bg-page px-1.5 py-0.5 text-[11px] font-semibold hover:text-accent">{s}</Link>)}
        <span className="ml-auto text-xs text-ink-2">{ago(c.last_seen)}</span>
      </div>
      <button className="mt-1 flex w-full items-start gap-1 text-left" onClick={() => setOpen(!open)}>
        {open ? <ChevronDown className="mt-0.5 h-4 w-4 shrink-0 text-ink-3" /> : <ChevronRight className="mt-0.5 h-4 w-4 shrink-0 text-ink-3" />}
        <span className="text-sm font-medium">{c.summary || c.title}</span>
      </button>
      {c.why_it_matters && <p className="ml-5 mt-0.5 text-sm text-ink-2"><span className="font-medium text-ink">Why it matters: </span>{c.why_it_matters}</p>}
      {open && (
        <ul className="ml-5 mt-2 space-y-1 border-l border-line pl-3">
          <li className="text-[11px] text-ink-3">{c.items?.length} related {c.items?.length === 1 ? "story" : "stories"} · first seen {when(c.first_seen)}</li>
          {c.items?.map((i: any) => (
            <li key={i.id} className="text-xs">
              <a href={i.url} target="_blank" rel="noreferrer" className="text-accent hover:underline">{i.title}</a>
              <span className="text-ink-3"> · {i.publisher || i.origin} · {when(i.published_at)}</span>
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}

function Filings() {
  const [days, setDays] = useState(3);
  const [type, setType] = useState("");
  const q = useQuery({ queryKey: ["filings", days, type], queryFn: () => api(`/news/filings?days=${days}${type ? `&event_type=${type}` : ""}`) });
  const types = ["announcement", "corporate_action", "board_meeting", "financial_result", "insider_trading", "shareholding"];
  return (
    <>
      <div className="mb-3 flex gap-2">
        <select className={cx(inputBase, "w-auto")} value={days} onChange={(e) => setDays(Number(e.target.value))}>{[1, 3, 7, 30].map((d) => <option key={d} value={d}>Last {d} day{d > 1 ? "s" : ""}</option>)}</select>
        <select className={cx(inputBase, "w-auto")} value={type} onChange={(e) => setType(e.target.value)}><option value="">All filing types</option>{types.map((t) => <option key={t} value={t}>{label(t)}</option>)}</select>
      </div>
      <Card pad={false}>
        {q.isLoading ? <div className="px-4"><Spinner /></div> : !q.data?.length ? <Empty>No filings collected for this period. Filings are ingested from NSE RSS in the pre-market and news stages.</Empty> : (
          <table className="w-full text-sm">
            <thead><tr className="text-xs text-ink-2"><th className="px-4 py-2 text-left font-medium">Company</th><th className="px-2 py-2 text-left font-medium">Type</th><th className="px-2 py-2 text-left font-medium">Filing</th><th className="px-4 py-2 text-right font-medium">Published</th></tr></thead>
            <tbody>
              {q.data.map((f: any) => (
                <tr key={f.id} className="border-t border-line align-top hover:bg-page">
                  <td className="px-4 py-2">{f.symbol ? <Link href={`/analysis/${f.symbol}`} className="font-medium hover:text-accent">{f.symbol}</Link> : <span className="text-ink-2">{f.company}</span>}</td>
                  <td className="px-2 py-2"><Badge>{label(f.type || "")}</Badge></td>
                  <td className="px-2 py-2">
                    {f.url ? <a href={f.url} target="_blank" rel="noreferrer" className="hover:text-accent">{f.title}<ExternalLink className="ml-1 inline h-3 w-3" /></a> : f.title}
                    {f.description && <p className="line-clamp-2 text-xs text-ink-2">{f.description}</p>}
                  </td>
                  <td className="whitespace-nowrap px-4 py-2 text-right text-xs text-ink-2">{when(f.published_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </>
  );
}

function Alerts() {
  const qc = useQueryClient();
  const [unread, setUnread] = useState(false);
  const [severity, setSeverity] = useState("");
  const q = useQuery({ queryKey: ["alerts", unread, severity], queryFn: () => api(`/alerts?days=14&unread_only=${unread}${severity ? `&severity=${severity}` : ""}`) });
  const refresh = () => { qc.invalidateQueries({ queryKey: ["alerts"] }); qc.invalidateQueries({ queryKey: ["dashboard"] }); };
  return (
    <>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <select className={cx(inputBase, "w-auto")} value={severity} onChange={(e) => setSeverity(e.target.value)}>
          <option value="">All severities</option><option value="critical">Critical</option><option value="important">Important</option><option value="informational">Informational</option>
        </select>
        <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={unread} onChange={(e) => setUnread(e.target.checked)} />Unread only</label>
        <Button size="sm" className="ml-auto" onClick={async () => { await post("/alerts/read-all"); refresh(); }}>Mark all read</Button>
        <Link href="/settings#rules" className="text-xs text-accent hover:underline">Edit alert rules</Link>
      </div>
      <Card pad={false}>
        {q.isLoading ? <div className="px-4"><Spinner /></div> : !q.data?.length ? <Empty>No alerts in the last 14 days.</Empty> : (
          <ul className="divide-y divide-line">
            {q.data.map((a: any) => (
              <li key={a.id} className={cx("flex items-start gap-3 px-4 py-3", !a.is_read && "bg-accent-soft/50")}>
                <SeverityBadge severity={a.severity} />
                <div className="min-w-0 flex-1">
                  <div className="text-sm">{a.symbol && <Link href={`/analysis/${a.symbol}`} className="mr-1.5 font-semibold hover:underline">{a.symbol}</Link>}<span className={cx(!a.is_read && "font-medium")}>{stripSym(a.title, a.symbol)}</span></div>
                  {a.message && <p className="text-xs text-ink-2">{a.message}</p>}
                  {a.links?.length > 0 && (
                    <div className="mt-1 flex flex-wrap gap-2 text-xs">
                      {a.links.map((l: any, i: number) => <a key={i} href={l.url} target="_blank" rel="noreferrer" className="text-accent hover:underline">{l.title || "Source"}</a>)}
                    </div>
                  )}
                </div>
                <div className="shrink-0 text-right text-xs text-ink-2">
                  <div>{when(a.created_at)}</div>
                  {!a.is_read && <button className="mt-1 text-accent hover:underline" onClick={async () => { await post(`/alerts/${a.id}/read`); refresh(); }}>Mark read</button>}
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  );
}
