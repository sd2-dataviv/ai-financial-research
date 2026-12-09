"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import StockSearch from "@/components/StockSearch";
import { Badge, Card, Page, Spinner } from "@/components/ui";

const POPULAR = ["RELIANCE", "HDFCBANK", "TCS", "INFY", "ICICIBANK", "BHARTIARTL", "SBIN", "ITC", "LT", "TATAMOTORS", "SUNPHARMA", "MARUTI"];

export default function AnalysisIndex() {
  const router = useRouter();
  const sectors = useQuery({ queryKey: ["sectors"], queryFn: () => api("/sectors"), staleTime: 600_000 });

  return (
    <Page title="Fundamental & Technical Analysis" subtitle="Interactive charts, indicators, financial statements, ratios and peers for any NSE-listed company. No AI involved: every figure is computed.">
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card title="Find a company">
          <StockSearch autoFocus onPick={(h) => router.push(`/analysis/${h.symbol}`)} />
          <div className="mt-3 flex flex-wrap gap-1.5">
            {POPULAR.map((s) => (
              <Link key={s} href={`/analysis/${s}`} className="rounded-full border border-line px-2.5 py-1 text-xs text-ink-2 hover:border-accent hover:text-accent">{s}</Link>
            ))}
          </div>
        </Card>
        <Card title="Sectors" pad={false}>
          {sectors.isLoading ? <div className="px-4"><Spinner /></div> : (
            <ul className="grid grid-cols-1 divide-y divide-line sm:grid-cols-2 sm:divide-y-0">
              {sectors.data?.map((s: any) => (
                <li key={s.slug} className="sm:border-b sm:border-line">
                  <Link href={`/analysis/sector/${s.slug}`} className="flex items-center gap-2 px-4 py-2 text-sm hover:bg-page">
                    <span className="flex-1 truncate">{s.name}</span>
                    {s.source === "custom" && <Badge tone="accent">Custom</Badge>}
                    <span className="text-xs text-ink-2 tnum">{s.members}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </Page>
  );
}
