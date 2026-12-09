"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Search, Trash2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { api, del } from "@/lib/api";
import { when } from "@/lib/format";
import { Badge, Card, cx, Empty, inputCls, LinkButton, Page, Spinner } from "@/components/ui";
import { Files, TYPE_LABEL } from "@/components/ReportFiles";

export default function ReportsPage() {
  const qc = useQueryClient();
  const [q, setQ] = useState("");
  const reports = useQuery({ queryKey: ["reports", q], queryFn: () => api(`/reports${q ? `?q=${encodeURIComponent(q)}` : ""}`) });

  return (
    <Page title="Reports & Presentations" subtitle="Every finished research run, with its documents."
      actions={<LinkButton href="/research" variant="primary">New research</LinkButton>}>
      <Card pad={false}>
        <div className="border-b border-line p-3">
          <div className="relative max-w-sm">
            <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-ink-3" />
            <input className={cx(inputCls, "pl-8")} placeholder="Filter by title" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
        </div>
        {reports.isLoading ? <div className="px-4"><Spinner /></div> : !reports.data?.length ? <Empty>No reports yet.</Empty> : (
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs text-ink-2">
                <th className="px-4 py-2 font-medium">Title</th><th className="px-2 py-2 font-medium">Type</th>
                <th className="px-2 py-2 text-right font-medium">Sections</th><th className="px-2 py-2 font-medium">Checks</th>
                <th className="px-2 py-2 font-medium">Files</th><th className="px-2 py-2 font-medium">Created</th><th />
              </tr>
            </thead>
            <tbody>
              {reports.data.map((r: any) => (
                <tr key={r.id} className="border-t border-line hover:bg-page">
                  <td className="px-4 py-2.5"><Link href={`/reports/${r.id}`} className="font-medium hover:text-accent">{r.title}</Link></td>
                  <td className="px-2"><Badge>{TYPE_LABEL[r.research_type] ?? r.research_type}</Badge></td>
                  <td className="px-2 text-right tnum">{r.sections}</td>
                  <td className="px-2">{r.flags ? <Badge tone="warn">{r.flags} to verify</Badge> : <Badge tone="pos">All figures matched</Badge>}</td>
                  <td className="px-2"><Files id={r.id} files={r.files} /></td>
                  <td className="px-2 text-xs text-ink-2">{when(r.created_at)}</td>
                  <td className="px-3 text-right">
                    <button className="text-ink-3 hover:text-neg" aria-label="Delete report"
                      onClick={async () => { if (confirm(`Delete "${r.title}" and its files?`)) { await del(`/reports/${r.id}`); qc.invalidateQueries({ queryKey: ["reports"] }); } }}>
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
