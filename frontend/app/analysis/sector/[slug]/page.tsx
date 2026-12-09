"use client";

import { useQuery } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { api } from "@/lib/api";
import { day, indian, signed, toneOf } from "@/lib/format";
import { Badge, Card, ErrorBox, Page, Spinner, Stat } from "@/components/ui";

export default function SectorPage() {
  const { slug } = useParams<{ slug: string }>();
  const s = useQuery({ queryKey: ["sector", slug], queryFn: () => api(`/sectors/${slug}`) });

  if (s.isLoading) return <Page title="Sector"><Spinner label="Loading constituents and quotes…" /></Page>;
  if (s.error || !s.data) return <Page title="Sector"><ErrorBox error={s.error} /></Page>;
  const d = s.data;
  const members = d.members as any[];
  const up = members.filter((m) => (m.change_pct ?? 0) > 0).length;
  const down = members.filter((m) => (m.change_pct ?? 0) < 0).length;

  return (
    <Page title={d.name} subtitle={d.description || (d.source === "custom" ? "Custom sector" : "Nifty sector index constituents")}
      actions={<Link href="/research" className="inline-flex h-9 items-center gap-1.5 rounded-md border border-accent bg-accent px-3.5 text-sm font-medium text-white hover:bg-accent-strong"><Sparkles className="h-4 w-4" />Research this sector</Link>}>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label={`Index (${d.index_ticker ?? "none"})`} value={<span className="tnum">{indian(d.index_quote?.close, 2)}</span>}
          sub={d.index_quote ? `${signed(d.index_quote.change_pct)} · ${day(d.index_quote.date)}` : "No index"} subTone={toneOf(d.index_quote?.change_pct)} />
        <Stat label="Constituents" value={members.length} />
        <Stat label="Advancing" value={<span className="text-pos">{up}</span>} />
        <Stat label="Declining" value={<span className="text-neg">{down}</span>} />
      </div>
      <Card className="mt-4" title="Constituents (sorted by day change)" pad={false}>
        <table className="w-full text-sm tnum">
          <thead><tr className="text-xs text-ink-2">
            <th className="px-4 py-2 text-left font-medium">Symbol</th><th className="px-2 py-2 text-left font-medium">Company</th>
            <th className="px-2 py-2 text-right font-medium">Close (₹)</th><th className="px-2 py-2 text-right font-medium">Day change</th>
            <th className="px-4 py-2 text-right font-medium">Date</th>
          </tr></thead>
          <tbody>
            {members.map((m) => (
              <tr key={m.symbol} className="border-t border-line hover:bg-page">
                <td className="px-4 py-2"><Link href={`/analysis/${m.symbol}`} className="font-medium hover:text-accent">{m.symbol}</Link></td>
                <td className="px-2 text-ink-2">{m.name}</td>
                <td className="px-2 text-right">{indian(m.close, 2)}</td>
                <td className={`px-2 text-right ${toneOf(m.change_pct)}`}>{signed(m.change_pct)}</td>
                <td className="px-4 text-right text-xs text-ink-2">{m.date ? day(m.date) : <Badge>No quote</Badge>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </Page>
  );
}
