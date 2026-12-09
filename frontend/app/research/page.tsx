"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, RotateCcw, Save, Sparkles, Trash2, Wand2, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { api, del, post } from "@/lib/api";
import { ago, when } from "@/lib/format";
import StockSearch from "@/components/StockSearch";
import { Badge, Button, Card, Check, cx, Empty, ErrorBox, Field, inputBase, inputCls, Page, Progress, Spinner, StatusDot } from "@/components/ui";

type Entity = { id: string; name: string };
type Spec = {
  research_type: "company" | "sector" | "comparison" | "portfolio";
  entities: string[];
  history_years: 3 | 5 | 10;
  parameters: string[];
  outputs: string[];
  sections?: string[] | null;
  instructions?: string | null;
  title?: string | null;
};

const EXAMPLES = [
  "Deep dive on Tata Steel for 5 years, focus on debt, cash flow and the 200-day moving average",
  "Indian private banking sector with the top 5 banks compared",
  "Compare TCS, Infosys and HCL Tech on growth, margins and valuation",
  "Review my portfolio: risks, concentration and technical position of each holding",
];

export default function ResearchPage() {
  const qc = useQueryClient();
  const catalog = useQuery({ queryKey: ["catalog"], queryFn: () => api("/research/catalog"), staleTime: Infinity });
  const sectors = useQuery({ queryKey: ["sectors"], queryFn: () => api("/sectors"), staleTime: 600_000 });
  const templates = useQuery({ queryKey: ["templates"], queryFn: () => api("/research/templates") });
  const jobs = useQuery({
    queryKey: ["jobs"], queryFn: () => api("/research/jobs?limit=30"),
    refetchInterval: (q) => ((q.state.data as any[])?.some((j) => j.status === "queued" || j.status === "running") ? 2500 : 20_000),
  });

  const [type, setType] = useState<Spec["research_type"]>("company");
  const [entities, setEntities] = useState<Entity[]>([]);
  const [years, setYears] = useState<3 | 5 | 10>(5);
  const [params, setParams] = useState<string[]>([]);
  const [outputs, setOutputs] = useState<string[]>(["pdf", "pptx"]);
  const [instructions, setInstructions] = useState("");
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [unresolved, setUnresolved] = useState<string[]>([]);
  const [tplName, setTplName] = useState("");

  useEffect(() => {
    if (catalog.data && params.length === 0) setParams(catalog.data.parameter_groups.filter((g: any) => g.default).map((g: any) => g.id));
  }, [catalog.data]); // eslint-disable-line react-hooks/exhaustive-deps

  const spec: Spec = useMemo(() => ({
    research_type: type, entities: entities.map((e) => e.id), history_years: years, parameters: params, outputs,
    instructions: instructions || null, title: title || null,
  }), [type, entities, years, params, outputs, instructions, title]);

  const sectionsPreview = useQuery({
    queryKey: ["sections", type, params.join(",")],
    queryFn: () => post("/research/sections", { ...spec, entities: [] }),
    enabled: params.length > 0,
  });

  const plan = useMutation({
    mutationFn: () => post("/research/plan", { text }),
    onSuccess: (r: any) => {
      const s: Spec = r.spec;
      setType(s.research_type);
      setEntities(r.resolved);
      setYears(s.history_years);
      setParams(s.parameters);
      setOutputs(s.outputs.length ? s.outputs : ["pdf", "pptx"]);
      setInstructions(s.instructions || "");
      setUnresolved(r.unresolved || []);
    },
  });

  const run = useMutation({
    mutationFn: () => post("/research/jobs", spec),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["jobs"] }),
  });
  const saveTpl = useMutation({
    mutationFn: () => post("/research/templates", { name: tplName, spec }),
    onSuccess: () => { setTplName(""); qc.invalidateQueries({ queryKey: ["templates"] }); },
  });

  const applyTemplate = (t: any) => {
    setType(t.spec.research_type); setYears(t.spec.history_years); setParams(t.spec.parameters);
    setOutputs(t.spec.outputs); setInstructions(t.spec.instructions || "");
    if (t.spec.research_type !== type) setEntities([]);
  };

  const setResearchType = (t: Spec["research_type"]) => {
    setType(t);
    if (t === "portfolio") setEntities([]);
    if (t === "company") setEntities((e) => e.slice(0, 1));
    if (t === "sector" || type === "sector") setEntities([]);
  };

  const addCompany = (h: { symbol: string; name: string }) => {
    setEntities((prev) => {
      if (prev.some((e) => e.id === h.symbol)) return prev;
      const next = [...prev, { id: h.symbol, name: h.name }];
      return type === "company" ? next.slice(-1) : next.slice(0, 6);
    });
  };

  const toggle = (list: string[], set: (v: string[]) => void, id: string, on: boolean) =>
    set(on ? [...list, id] : list.filter((x) => x !== id));

  const ready = type === "portfolio" || (type === "company" && entities.length === 1) || (type === "sector" && entities.length === 1)
    || (type === "comparison" && entities.length >= 2);

  if (catalog.isLoading) return <Page title="AI Research"><Spinner /></Page>;
  const cat = catalog.data;

  return (
    <Page title="AI Research" subtitle="Describe what you want, or build the research yourself. Figures are computed from data; the AI writes the interpretation.">
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1fr)_380px]">
        <div className="space-y-4">
          <Card title={<span className="flex items-center gap-1.5"><Wand2 className="h-4 w-4 text-accent" />Describe your research</span>}>
            <textarea className={cx(inputCls, "h-20 resize-y py-2")} value={text} onChange={(e) => setText(e.target.value)}
              placeholder="e.g. Deep dive on Reliance for 10 years with technicals and competitor benchmarking" />
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <Button variant="primary" onClick={() => plan.mutate()} loading={plan.isPending} disabled={text.trim().length < 4}>Plan with AI</Button>
              {plan.isPending && <span className="text-xs text-ink-2">The local model is reading your request (about 20–60 s)…</span>}
              {plan.isSuccess && !plan.isPending && <span className="text-xs text-pos">Plan applied below. Review it, then run.</span>}
            </div>
            {!text && (
              <div className="mt-3 flex flex-wrap gap-1.5">
                {EXAMPLES.map((e) => (
                  <button key={e} onClick={() => setText(e)} className="rounded-full border border-line px-2.5 py-1 text-xs text-ink-2 hover:border-accent hover:text-accent">{e}</button>
                ))}
              </div>
            )}
            <div className="mt-2"><ErrorBox error={plan.error} /></div>
            {unresolved.length > 0 && (
              <p className="mt-2 text-xs text-neg">Could not match: {unresolved.join(", ")}. Add them with the search below.</p>
            )}
          </Card>

          <Card title="Research builder">
            <div className="space-y-5">
              <div>
                <Label>Research type</Label>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
                  {cat.research_types.map((t: any) => (
                    <button key={t.id} onClick={() => setResearchType(t.id)}
                      className={cx("rounded-md border px-3 py-2 text-left", type === t.id ? "border-accent bg-accent-soft" : "border-line hover:bg-page")}>
                      <div className="text-sm font-medium">{t.label}</div>
                      <div className="text-[11px] text-ink-2">{t.description}</div>
                    </button>
                  ))}
                </div>
              </div>

              {type !== "portfolio" && (
                <div>
                  <Label>{type === "sector" ? "Sector" : type === "company" ? "Company" : "Companies (2 to 6)"}</Label>
                  {type === "sector" ? (
                    <select className={inputCls} value={entities[0]?.id ?? ""}
                      onChange={(e) => { const s = sectors.data?.find((x: any) => x.slug === e.target.value); setEntities(s ? [{ id: s.slug, name: s.name }] : []); }}>
                      <option value="">Choose a sector…</option>
                      {sectors.data?.map((s: any) => <option key={s.slug} value={s.slug}>{s.name} ({s.members} companies{s.source === "custom" ? ", custom" : ""})</option>)}
                    </select>
                  ) : (
                    <>
                      <StockSearch onPick={addCompany} />
                      {entities.length > 0 && (
                        <div className="mt-2 flex flex-wrap gap-1.5">
                          {entities.map((e) => (
                            <span key={e.id} className="inline-flex items-center gap-1 rounded-md border border-line bg-page py-0.5 pl-2 pr-1 text-xs">
                              <b>{e.id}</b><span className="text-ink-2">{e.name}</span>
                              <button className="rounded p-0.5 hover:bg-line" onClick={() => setEntities(entities.filter((x) => x.id !== e.id))} aria-label={`Remove ${e.id}`}><X className="h-3 w-3" /></button>
                            </span>
                          ))}
                        </div>
                      )}
                    </>
                  )}
                </div>
              )}

              <div>
                <Label>History</Label>
                <div className="inline-flex rounded-md border border-line-2 p-0.5">
                  {cat.history_years.map((y: 3 | 5 | 10) => (
                    <button key={y} onClick={() => setYears(y)}
                      className={cx("rounded px-3 py-1 text-sm", years === y ? "bg-accent text-white" : "text-ink-2 hover:text-ink")}>{y} years</button>
                  ))}
                </div>
                {years === 10 && <p className="mt-1 text-[11px] text-ink-2">Free data usually covers about 4 fiscal years; the report states the actual coverage.</p>}
              </div>

              <div>
                <div className="mb-1.5 flex items-center justify-between">
                  <Label className="mb-0">Parameters</Label>
                  <div className="flex gap-2 text-xs">
                    <button className="text-accent hover:underline" onClick={() => setParams(cat.parameter_groups.map((g: any) => g.id))}>All</button>
                    <button className="text-accent hover:underline" onClick={() => setParams(cat.parameter_groups.filter((g: any) => g.default).map((g: any) => g.id))}>Defaults</button>
                  </div>
                </div>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
                  {cat.parameter_groups.map((g: any) => (
                    <Check key={g.id} checked={params.includes(g.id)} onChange={(on) => toggle(params, setParams, g.id, on)} label={g.label} description={g.description} />
                  ))}
                </div>
              </div>

              <div>
                <Label>Outputs</Label>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
                  {cat.output_formats.map((o: any) => (
                    <Check key={o.id} checked={outputs.includes(o.id)} onChange={(on) => toggle(outputs, setOutputs, o.id, on)} label={o.label} />
                  ))}
                </div>
                <p className="mt-1 text-[11px] text-ink-2">Every report is also viewable in the browser.</p>
              </div>

              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                <Field label="Specific instructions (optional)" hint="Questions to answer or areas to emphasise.">
                  <textarea className={cx(inputCls, "h-20 resize-y py-2")} value={instructions} onChange={(e) => setInstructions(e.target.value)} />
                </Field>
                <Field label="Report title (optional)">
                  <input className={inputCls} value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Generated from the subject if empty" />
                </Field>
              </div>

              <div className="flex flex-wrap items-center gap-2 border-t border-line pt-4">
                <Button variant="primary" onClick={() => run.mutate()} loading={run.isPending} disabled={!ready}>
                  <Sparkles className="h-4 w-4" />Run research
                </Button>
                {!ready && <span className="text-xs text-ink-2">{type === "comparison" ? "Add at least two companies." : type === "sector" ? "Choose a sector." : "Choose a company."}</span>}
                <div className="ml-auto flex items-center gap-1.5">
                  <input className={cx(inputBase, "h-8 w-44")} value={tplName} onChange={(e) => setTplName(e.target.value)} placeholder="Template name" />
                  <Button size="sm" onClick={() => saveTpl.mutate()} disabled={!tplName.trim()} loading={saveTpl.isPending}><Save className="h-3.5 w-3.5" />Save as template</Button>
                </div>
              </div>
              <ErrorBox error={run.error || saveTpl.error} />
            </div>
          </Card>
        </div>

        <div className="space-y-4">
          <Card title="Report outline">
            {sectionsPreview.data ? (
              <ol className="list-decimal space-y-0.5 pl-5 text-sm">
                {sectionsPreview.data.sections.map((s: any) => <li key={s.id}>{s.title}</li>)}
                <li className="text-ink-2">Appendix: sources, data dates, assumptions, methodology</li>
              </ol>
            ) : <Spinner />}
          </Card>

          <Card title="Templates" pad={false}>
            {templates.data?.length ? (
              <ul className="divide-y divide-line">
                {templates.data.map((t: any) => (
                  <li key={t.id} className="flex items-center gap-2 px-4 py-2 text-sm">
                    <button className="flex-1 truncate text-left hover:text-accent" onClick={() => applyTemplate(t)} title="Apply this template">{t.name}</button>
                    <Badge>{t.spec.research_type}</Badge>
                    <button className="text-ink-3 hover:text-neg" aria-label="Delete template"
                      onClick={async () => { await del(`/research/templates/${t.id}`); qc.invalidateQueries({ queryKey: ["templates"] }); }}>
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </li>
                ))}
              </ul>
            ) : <Empty>Save a builder setup to reuse it.</Empty>}
          </Card>

          <Card title="Research jobs" pad={false}>
            {jobs.isLoading ? <div className="px-4"><Spinner /></div> : !jobs.data?.length ? <Empty>No research run yet.</Empty> : (
              <ul className="divide-y divide-line">
                {jobs.data.map((j: any) => <JobRow key={j.id} job={j} />)}
              </ul>
            )}
          </Card>
        </div>
      </div>
    </Page>
  );
}

function Label({ children, className }: { children: React.ReactNode; className?: string }) {
  return <div className={cx("mb-1.5 text-xs font-semibold uppercase tracking-wide text-ink-2", className)}>{children}</div>;
}

function JobRow({ job }: { job: any }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const active = job.status === "queued" || job.status === "running";
  return (
    <li className="px-4 py-2.5">
      <div className="flex items-center gap-2">
        <StatusDot status={job.status} />
        <button className="flex-1 truncate text-left text-sm font-medium" onClick={() => setOpen(!open)}>{job.title}</button>
        {job.report_id && job.status === "done" && (
          <Link href={`/reports/${job.report_id}`} className="inline-flex items-center gap-0.5 text-xs text-accent hover:underline">Open<ArrowRight className="h-3 w-3" /></Link>
        )}
        {job.status === "failed" && (
          <button className="text-xs text-accent hover:underline" onClick={async () => { await post(`/research/jobs/${job.id}/retry`); qc.invalidateQueries({ queryKey: ["jobs"] }); }}>
            <RotateCcw className="inline h-3 w-3" /> Retry
          </button>
        )}
      </div>
      {active ? (
        <div className="mt-1.5"><Progress value={job.progress} /><div className="mt-1 text-[11px] text-ink-2">{job.stage} · {job.progress}%</div></div>
      ) : (
        <div className="mt-0.5 text-[11px] text-ink-2">{job.status === "failed" ? <span className="text-neg">Failed: {job.error?.split("\n")[0]}</span> : ago(job.finished_at || job.created_at)}</div>
      )}
      {open && job.log?.length > 0 && (
        <ol className="mt-2 space-y-0.5 border-l border-line pl-3 text-[11px] text-ink-2">
          {job.log.map((l: any, i: number) => <li key={i}><span className="tnum text-ink-3">{when(l.at)}</span> {l.stage}</li>)}
        </ol>
      )}
    </li>
  );
}
