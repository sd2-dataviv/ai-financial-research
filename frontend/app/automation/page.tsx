"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Play } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { api, post, put } from "@/lib/api";
import { day, when } from "@/lib/format";
import DailyBrief from "@/components/DailyBrief";
import { Badge, Button, Card, cx, Empty, ErrorBox, inputBase, inputCls, Page, Spinner, StatusDot } from "@/components/ui";

const NAMES: Record<string, string> = { premarket: "Pre-market", intraday: "Market hours", news: "News & filings", postmarket: "Post-market", evening: "Evening brief" };

export default function AutomationPage() {
  return <Suspense fallback={<Page title="Automation & Schedule"><Spinner /></Page>}><Automation /></Suspense>;
}

function Automation() {
  const qc = useQueryClient();
  const sp = useSearchParams();
  const auto = useQuery({ queryKey: ["automation"], queryFn: () => api("/automation") });
  const runs = useQuery({
    queryKey: ["schedule-runs"], queryFn: () => api("/automation/runs?limit=60"),
    refetchInterval: (q) => ((q.state.data as any[])?.some((r) => r.status === "queued" || r.status === "running") ? 3000 : 30_000),
  });
  const dailies = useQuery({ queryKey: ["dailies"], queryFn: () => api("/daily-reports") });
  const [dailyId, setDailyId] = useState<number | null>(sp.get("daily") ? Number(sp.get("daily")) : null);
  useEffect(() => { if (!dailyId && dailies.data?.length) setDailyId(dailies.data[0].id); }, [dailies.data, dailyId]);
  const daily = useQuery({ queryKey: ["daily", dailyId], queryFn: () => api(`/daily-reports/${dailyId}`), enabled: !!dailyId });

  const run = useMutation({
    mutationFn: (stage: string) => post(`/automation/run/${stage}`),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["schedule-runs"] }); qc.invalidateQueries({ queryKey: ["automation"] }); },
  });
  const saveSchedule = useMutation({
    mutationFn: (patch: any) => put("/settings/schedule", patch),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["automation"] }),
  });

  // refresh the brief list when an evening run finishes
  const lastEvening = runs.data?.find((r: any) => r.stage === "evening");
  useEffect(() => { if (lastEvening?.status === "done") qc.invalidateQueries({ queryKey: ["dailies"] }); }, [lastEvening?.status, qc]);

  return (
    <Page title="Automation & Schedule" subtitle="The daily monitoring cycle for holdings and watchlist. Times are IST; market stages run on weekdays, news every day. Run any stage now to test it.">
      {auto.isLoading ? <Spinner /> : auto.error ? <ErrorBox error={auto.error} /> : (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-5">
          {auto.data.stages.map((s: any) => (
            <StageCard key={s.id} stage={s} onRun={() => run.mutate(s.id)} running={run.isPending && run.variables === s.id}
              onSave={(cfg) => saveSchedule.mutate({ [s.id]: cfg })} />
          ))}
        </div>
      )}
      <div className="mt-2"><ErrorBox error={run.error || saveSchedule.error} /></div>

      <div className="mt-4 grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1fr)_420px]">
        <Card title="Daily intelligence brief" action={dailies.data?.length > 0 && (
          <select className={cx(inputBase, "h-7 w-auto text-xs")} value={dailyId ?? ""} onChange={(e) => setDailyId(Number(e.target.value))}>
            {dailies.data.map((d: any) => <option key={d.id} value={d.id}>{day(d.date)} · {when(d.created_at)}</option>)}
          </select>
        )}>
          {dailies.isLoading || daily.isLoading ? <Spinner /> : daily.data ? <DailyBrief report={daily.data} /> :
            <Empty>No brief yet. Add holdings or watchlist companies, then run the Evening stage.</Empty>}
        </Card>

        <Card title="Run history" pad={false}>
          {runs.isLoading ? <div className="px-4"><Spinner /></div> : !runs.data?.length ? <Empty>No runs yet.</Empty> : (
            <ul className="max-h-[640px] divide-y divide-line overflow-auto">
              {runs.data.map((r: any) => (
                <li key={r.id} className="px-4 py-2">
                  <div className="flex items-center gap-2 text-sm">
                    <StatusDot status={r.status} /><span className="font-medium">{NAMES[r.stage] ?? r.stage}</span>
                    <Badge>{r.trigger}</Badge><span className="ml-auto text-xs text-ink-2">{when(r.started_at)}</span>
                  </div>
                  {r.detail && <RunDetail detail={r.detail} />}
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </Page>
  );
}

function RunDetail({ detail }: { detail: any }) {
  const entries = Object.entries(detail).filter(([k, v]) => !["daily_report_id", "trace", "error"].includes(k) && v !== null && v !== undefined && typeof v !== "object");
  const err = detail.error;
  return (
    <div className="mt-1 text-[11px] text-ink-2">
      {entries.map(([k, v]) => <span key={k} className="mr-3">{k.replace(/_/g, " ")}: <b className="text-ink tnum">{String(v)}</b></span>)}
      {err && <div className="text-neg">{String(err).split("\n")[0]}</div>}
    </div>
  );
}

function StageCard({ stage, onRun, running, onSave }: { stage: any; onRun: () => void; running: boolean; onSave: (cfg: any) => void }) {
  const [cfg, setCfg] = useState<any>(stage.config || {});
  useEffect(() => setCfg(stage.config || {}), [stage.config]);
  const dirty = JSON.stringify(cfg) !== JSON.stringify(stage.config || {});
  const lr = stage.last_run;
  return (
    <div className="flex flex-col rounded-lg border border-line bg-surface p-3">
      <div className="flex items-center gap-2">
        <span className="text-sm font-semibold">{NAMES[stage.id] ?? stage.id}</span>
        <label className="ml-auto flex items-center gap-1 text-xs text-ink-2">
          <input type="checkbox" checked={!!cfg.enabled} onChange={(e) => setCfg({ ...cfg, enabled: e.target.checked })} />On
        </label>
      </div>
      <p className="mt-1 flex-1 text-[11px] leading-snug text-ink-2">{stage.description}</p>
      <div className="mt-2 grid grid-cols-2 gap-1.5 text-xs">
        {"time" in cfg && <TimeInput label="At" value={cfg.time} onChange={(v) => setCfg({ ...cfg, time: v })} />}
        {"start" in cfg && <TimeInput label="From" value={cfg.start} onChange={(v) => setCfg({ ...cfg, start: v })} />}
        {"end" in cfg && <TimeInput label="To" value={cfg.end} onChange={(v) => setCfg({ ...cfg, end: v })} />}
        {"every_minutes" in cfg && (
          <label className="col-span-2 flex items-center gap-1.5">Every
            <input type="number" min={5} max={240} className={cx(inputBase, "h-7 w-16 px-2 text-xs")} value={cfg.every_minutes} onChange={(e) => setCfg({ ...cfg, every_minutes: Number(e.target.value) })} />min
          </label>
        )}
      </div>
      <div className="mt-2 text-[11px] text-ink-2">
        {lr ? <span className="inline-flex items-center gap-1"><StatusDot status={lr.status} />Last: {when(lr.started_at)} ({lr.trigger})</span> : "Never run"}
      </div>
      <div className="mt-2 flex gap-1.5">
        <Button size="sm" variant="primary" onClick={onRun} loading={running}><Play className="h-3 w-3" />Run now</Button>
        {dirty && <Button size="sm" onClick={() => onSave(cfg)}>Save</Button>}
      </div>
    </div>
  );
}

function TimeInput({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  return (
    <label className="flex items-center gap-1">{label}
      <input type="time" className={cx(inputCls, "h-7 px-1.5 text-xs")} value={value} onChange={(e) => onChange(e.target.value)} />
    </label>
  );
}
