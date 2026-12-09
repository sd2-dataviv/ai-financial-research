"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import Link from "next/link";
import { api, del, post } from "@/lib/api";
import { day, inr, signed, toneOf } from "@/lib/format";
import StockSearch from "@/components/StockSearch";
import { Card, Empty, ErrorBox, Page, Spinner } from "@/components/ui";

export default function WatchlistPage() {
  const qc = useQueryClient();
  const list = useQuery({ queryKey: ["watchlist"], queryFn: () => api("/watchlist") });
  const add = useMutation({
    mutationFn: (symbol: string) => post("/watchlist", { symbol }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["watchlist"] }); qc.invalidateQueries({ queryKey: ["dashboard"] }); },
  });

  return (
    <Page title="Watchlist" subtitle="Companies you follow without holding. They get the same daily news, filing and signal monitoring as holdings.">
      <Card className="mb-4">
        <div className="max-w-lg"><StockSearch placeholder="Add a company to the watchlist…" onPick={(h) => add.mutate(h.symbol)} /></div>
        <div className="mt-2"><ErrorBox error={add.error} /></div>
      </Card>
      <Card pad={false}>
        {list.isLoading ? <div className="px-4"><Spinner /></div> : !list.data?.length ? <Empty>Your watchlist is empty.</Empty> : (
          <table className="w-full text-sm tnum">
            <thead><tr className="text-xs text-ink-2">
              <th className="px-4 py-2 text-left font-medium">Company</th><th className="px-3 py-2 text-left font-medium">Sector</th>
              <th className="px-3 py-2 text-right font-medium">Last close</th><th className="px-3 py-2 text-right font-medium">Day change</th>
              <th className="px-3 py-2 text-right font-medium">Date</th><th className="px-3 py-2 text-left font-medium">Notes</th><th />
            </tr></thead>
            <tbody>
              {list.data.map((w: any) => (
                <tr key={w.symbol} className="border-t border-line hover:bg-page">
                  <td className="px-4 py-2"><Link href={`/analysis/${w.symbol}`} className="font-medium hover:text-accent">{w.symbol}</Link><div className="text-xs text-ink-2">{w.name}</div></td>
                  <td className="px-3 text-xs text-ink-2">{w.sector || "–"}</td>
                  <td className="px-3 text-right">{inr(w.close)}</td>
                  <td className={`px-3 text-right ${toneOf(w.change_pct)}`}>{signed(w.change_pct)}</td>
                  <td className="px-3 text-right text-xs text-ink-2">{day(w.date)}</td>
                  <td className="px-3 text-xs text-ink-2">{w.notes}</td>
                  <td className="px-3 text-right">
                    <button className="text-ink-3 hover:text-neg" aria-label={`Remove ${w.symbol}`}
                      onClick={async () => { await del(`/watchlist/${w.symbol}`); qc.invalidateQueries({ queryKey: ["watchlist"] }); }}>
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </Page>
  );
}
