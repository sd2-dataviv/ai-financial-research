"use client";

import { useQuery } from "@tanstack/react-query";
import { X } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Fragment, Suspense, useState } from "react";
import { api } from "@/lib/api";
import { ago, indian, when } from "@/lib/format";
import { Badge, Card, cx, Empty, ErrorBox, inputBase, inputCls, Page, Spinner, StatusDot } from "@/components/ui";

export default function AgentsPage() {
  return <Suspense fallback={<Page title="AI Agents"><Spinner /></Page>}><Agents /></Suspense>;
}

const secs = (ms?: number | null) => (ms == null ? "–" : ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`);

function Agents() {
  const sp = useSearchParams();
  const [agent, setAgent] = useState(sp.get("agent") || "");
  const [status, setStatus] = useState("");
  const [open, setOpen] = useState<number | null>(null);
  const overview = useQuery({ queryKey: ["agents"], queryFn: () => api("/agents"), refetchInterval: 30_000 });
  const runs = useQuery({
    queryKey: ["runs", agent, status],
    queryFn: () => api(`/agents/runs?limit=150${agent ? `&agent=${agent}` : ""}${status ? `&status=${status}` : ""}`),
    refetchInterval: 15_000,
  });

  return (
    <Page title="AI Agents" subtitle="Each agent is a focused prompt with a fixed output schema, run on the local model. Every call is logged with its input and output for audit.">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-5">
        {overview.data?.map((a: any) => (
          <button key={a.id} onClick={() => setAgent(agent === a.id ? "" : a.id)}
            className={cx("rounded-lg border bg-surface px-3 py-2.5 text-left", agent === a.id ? "border-accent ring-2 ring-accent/20" : "border-line hover:border-line-2")}>
            <div className="text-sm font-semibold">{a.name}</div>
            <div className="mt-0.5 line-clamp-2 text-[11px] text-ink-2">{a.role}</div>
            <div className="mt-2 flex flex-wrap gap-x-3 text-[11px] text-ink-2 tnum">
              <span><b className="text-ink">{indian(a.runs)}</b> runs</span>
              {a.errors > 0 && <span className="text-neg">{a.errors} errors</span>}
              <span>avg {secs(a.avg_ms)}</span>
              {a.last_run && <span>{ago(a.last_run)}</span>}
            </div>
          </button>
        ))}
      </div>

      <Card className="mt-4" title="Run log" pad={false} action={
        <div className="flex gap-2">
          {agent && <Badge tone="accent">{agent} <button onClick={() => setAgent("")} aria-label="Clear agent filter"><X className="h-3 w-3" /></button></Badge>}
          <select className={cx(inputBase, "h-7 w-auto text-xs")} value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All statuses</option><option value="ok">OK</option><option value="error">Errors</option>
          </select>
        </div>}>
        {runs.isLoading ? <div className="px-4"><Spinner /></div> : !runs.data?.length ? <Empty>No agent runs yet.</Empty> : (
          <table className="w-full text-sm tnum">
            <thead><tr className="text-xs text-ink-2">
              {["Agent", "Status", "Model", "Duration", "Tokens in / out", "Attempts", "Job", "When"].map((h) => <th key={h} className="px-3 py-2 text-left font-medium">{h}</th>)}
            </tr></thead>
            <tbody>
              {runs.data.map((r: any) => (
                <Fragment key={r.id}>
                  <tr onClick={() => setOpen(open === r.id ? null : r.id)} className={cx("cursor-pointer border-t border-line hover:bg-page", open === r.id && "bg-page")}>
                    <td className="px-3 py-2 font-medium">{r.agent}</td>
                    <td className="px-3"><span className="inline-flex items-center gap-1.5"><StatusDot status={r.status} />{r.status}</span></td>
                    <td className="px-3 text-xs text-ink-2">{r.model}</td>
                    <td className="px-3">{secs(r.duration_ms)}</td>
                    <td className="px-3 text-xs">{r.prompt_tokens ?? "–"} / {r.completion_tokens ?? "–"}</td>
                    <td className="px-3">{r.attempts}</td>
                    <td className="px-3 text-xs text-ink-2">{r.job_id ? r.job_id.slice(0, 8) : "–"}</td>
                    <td className="px-3 text-xs text-ink-2">{when(r.created_at)}</td>
                  </tr>
                  {open === r.id && <tr><td colSpan={8} className="border-t border-line bg-page px-3 py-3"><RunDetail id={r.id} /></td></tr>}
                </Fragment>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </Page>
  );
}

function RunDetail({ id }: { id: number }) {
  const q = useQuery({ queryKey: ["run", id], queryFn: () => api(`/agents/runs/${id}`) });
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorBox error={q.error} />;
  const r = q.data;
  const show = (v: any) => (typeof v === "string" ? v : JSON.stringify(v, null, 2));
  return (
    <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
      {r.error && <div className="lg:col-span-2"><ErrorBox error={r.error} /></div>}
      <Block title="Input (system and user prompt)" text={show(r.input)} />
      <Block title={r.output ? "Output (validated JSON)" : "Raw model text"} text={show(r.output ?? r.raw_text)} />
    </div>
  );
}

function Block({ title, text }: { title: string; text: string }) {
  return (
    <div className="min-w-0">
      <div className="mb-1 text-xs font-semibold text-ink-2">{title}</div>
      <pre className="max-h-96 overflow-auto whitespace-pre-wrap break-words rounded-md border border-line bg-surface p-3 text-[11px] leading-relaxed">{text}</pre>
    </div>
  );
}
