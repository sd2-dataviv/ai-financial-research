"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, BookOpen, HelpCircle, Newspaper, Printer, RefreshCw, ShieldCheck, Sparkles } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Fragment, useState, type ReactNode } from "react";
import { api, fileUrl, post } from "@/lib/api";
import { when } from "@/lib/format";
import { Files, TYPE_LABEL } from "@/components/ReportFiles";
import { Badge, Button, Card, DataTable, ErrorBox, Page, Spinner } from "@/components/ui";

const BASIS: Record<string, { label: string; tone: "pos" | "neutral" | "accent" | "warn"; icon: ReactNode }> = {
  verified_fact: { label: "Verified fact", tone: "pos", icon: <ShieldCheck className="h-3 w-3" /> },
  reported_news: { label: "Reported", tone: "neutral", icon: <Newspaper className="h-3 w-3" /> },
  ai_interpretation: { label: "AI interpretation", tone: "accent", icon: <Sparkles className="h-3 w-3" /> },
  model_background: { label: "Background (unverified)", tone: "warn", icon: <HelpCircle className="h-3 w-3" /> },
};

export default function ReportViewer() {
  const { id } = useParams<{ id: string }>();
  const [rendering, setRendering] = useState(false);
  const r = useQuery({
    queryKey: ["report", id], queryFn: () => api(`/reports/${id}`),
    // documents render after the report is saved; poll briefly until they appear
    refetchInterval: (q) => {
      const d = q.state.data as any;
      if (!d) return false;
      const young = Date.now() - new Date(d.created_at).getTime() < 10 * 60_000;
      return (rendering || young) && !Object.keys(d.files || {}).length ? 4000 : false;
    },
  });

  if (r.isLoading) return <Page title="Report"><Spinner /></Page>;
  if (r.error || !r.data) return <Page title="Report"><ErrorBox error={r.error || "Not found"} /></Page>;
  const rep = r.data;
  const flagsBySection: Record<string, any[]> = {};
  for (const f of rep.flags || []) (flagsBySection[f.section] ||= []).push(f);
  const ap = rep.appendix || {};

  return (
    <Page
      title={rep.title}
      subtitle={<span className="flex flex-wrap items-center gap-2">
        <Badge>{TYPE_LABEL[rep.research_type] ?? rep.research_type}</Badge>
        <span>{when(rep.created_at)}</span><span>·</span><span>{rep.spec?.history_years}-year history</span>
        {rep.model && <><span>·</span><span>written by {rep.model}</span></>}
      </span>}
      actions={<>
        <Files id={rep.id} files={rep.files} large />
        <a href={`/api/reports/${rep.id}/html`} target="_blank" rel="noreferrer" className="inline-flex h-9 items-center gap-1.5 rounded-md border border-line-2 bg-surface px-3 text-sm font-medium hover:bg-page">
          <Printer className="h-4 w-4" />Printable
        </a>
        <Button onClick={async () => { await post(`/reports/${rep.id}/render`); setRendering(true); setTimeout(() => r.refetch(), 1500); }} title="Re-create the PDF, PPTX and XLSX files">
          <RefreshCw className="h-4 w-4" />Re-render
        </Button>
      </>}
    >
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[220px_minmax(0,1fr)]">
        <nav className="hidden lg:block">
          <div className="sticky top-4 space-y-0.5 text-[13px]">
            <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-ink-2">Contents</div>
            {rep.sections.map((s: any, i: number) => (
              <a key={s.id} href={`#${s.id}`} className="flex items-center gap-1.5 rounded px-2 py-1 text-ink-2 hover:bg-surface hover:text-ink">
                <span className="w-5 text-right text-ink-3 tnum">{i + 1}</span><span className="flex-1 truncate">{s.title}</span>
                {flagsBySection[s.id] && <AlertTriangle className="h-3 w-3 text-amber-600" aria-label="has figures to verify" />}
              </a>
            ))}
            <a href="#appendix" className="flex items-center gap-1.5 rounded px-2 py-1 text-ink-2 hover:bg-surface hover:text-ink">
              <span className="w-5" /><BookOpen className="h-3 w-3" />Appendix
            </a>
          </div>
        </nav>

        <div className="min-w-0 space-y-4">
          <div className="flex flex-wrap items-center gap-2 rounded-lg border border-line bg-surface px-4 py-2.5 text-xs text-ink-2">
            <span className="font-medium text-ink">Content labels:</span>
            {Object.entries(BASIS).map(([k, b]) => <Badge key={k} tone={b.tone}>{b.icon}{b.label}</Badge>)}
            <span className="ml-auto">
              {rep.flags?.length
                ? <span className="text-amber-800"><AlertTriangle className="mr-1 inline h-3.5 w-3.5" />{rep.flags.length} figure{rep.flags.length > 1 ? "s" : ""} in the text could not be matched to the computed data</span>
                : <span className="text-pos"><ShieldCheck className="mr-1 inline h-3.5 w-3.5" />All figures in the text match the computed data</span>}
            </span>
          </div>

          {rep.sections.map((s: any, i: number) => (
            <section key={s.id} id={s.id} className="scroll-mt-4 rounded-lg border border-line bg-surface">
              <header className="flex items-baseline gap-2 border-b border-line px-5 py-3">
                <span className="text-ink-3 tnum">{i + 1}.</span>
                <h2 className="flex-1 text-base font-semibold">{s.title}</h2>
                <Link href={`/agents?agent=${s.agent}`} className="text-[11px] text-ink-3 hover:text-accent">{s.agent?.replace(/_/g, " ")}</Link>
              </header>
              <div className="space-y-4 px-5 py-4">
                {s.key_points?.length > 0 && (
                  <ul className="space-y-1 rounded-md bg-accent-soft px-4 py-3 text-sm">
                    {s.key_points.map((k: string, j: number) => <li key={j} className="flex gap-2"><span className="text-accent">•</span><span>{k}</span></li>)}
                  </ul>
                )}
                {s.paragraphs?.map((p: any, j: number) => {
                  const b = BASIS[p.basis] || BASIS.ai_interpretation;
                  return (
                    <div key={j}>
                      <Badge tone={b.tone} className="mb-1">{b.icon}{b.label}</Badge>
                      <p className="text-[14px] leading-relaxed">{p.text}</p>
                    </div>
                  );
                })}
                {s.error && <ErrorBox error={`This section could not be generated: ${s.error}`} />}
                {flagsBySection[s.id] && (
                  <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
                    <div className="mb-1 font-semibold"><AlertTriangle className="mr-1 inline h-3.5 w-3.5" />Figures to verify</div>
                    <ul className="space-y-1">
                      {flagsBySection[s.id].map((f, j) => <li key={j}><b>{f.value}</b>: “{f.context}”</li>)}
                    </ul>
                  </div>
                )}
                {s.charts?.map((c: any) => (
                  <figure key={c.id} className="rounded-md border border-line p-3">
                    <figcaption className="mb-2 text-sm font-medium">{c.title}</figcaption>
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={fileUrl(c.path)} alt={`${c.title}. ${c.caption}`} className="mx-auto max-h-[520px] w-auto max-w-full" />
                    {c.caption && <p className="mt-2 text-xs text-ink-2">{c.caption}</p>}
                  </figure>
                ))}
                {s.tables?.map((t: any) => (
                  <div key={t.id}>
                    <h3 className="mb-1.5 text-sm font-medium">{t.title}</h3>
                    <DataTable table={t} />
                  </div>
                ))}
              </div>
            </section>
          ))}

          <div id="appendix" className="scroll-mt-4 space-y-4">
            <Card title="Appendix A: Sources">
              <ol className="space-y-1 text-sm">
                {(rep.sources || []).map((s: any) => (
                  <li key={s.id} className="flex gap-2">
                    <span className="w-6 shrink-0 text-right text-ink-3 tnum">[{s.id}]</span>
                    <span>
                      {s.url ? <a href={s.url} target="_blank" rel="noreferrer" className="text-accent hover:underline">{s.title}</a> : s.title}
                      <span className="text-xs text-ink-2"> · {[s.publisher, s.kind, s.as_of && `as of ${s.as_of}`, s.accessed && `accessed ${s.accessed}`].filter(Boolean).join(" · ")}</span>
                    </span>
                  </li>
                ))}
              </ol>
            </Card>
            {ap.data_dates && (
              <Card title="Appendix B: Data dates">
                <dl className="grid grid-cols-[max-content_1fr] gap-x-6 gap-y-1 text-sm">
                  {Object.entries(ap.data_dates).map(([k, v]) => <Fragment key={k}><dt className="text-ink-2">{k}</dt><dd className="tnum">{String(v)}</dd></Fragment>)}
                </dl>
              </Card>
            )}
            {ap.assumptions?.length > 0 && (
              <Card title="Appendix C: Assumptions and data notes">
                <ul className="list-disc space-y-1 pl-5 text-sm">{ap.assumptions.map((a: string, i: number) => <li key={i}>{a}</li>)}</ul>
              </Card>
            )}
            {ap.methodology?.length > 0 && (
              <Card title="Appendix D: Methodology">
                <DataTable compact table={{ columns: ["Metric", "Method"], rows: ap.methodology.map((m: any) => [m.metric, m.method]) }} />
              </Card>
            )}
            {rep.flags?.length > 0 && (
              <Card title="Appendix E: Validation">
                <DataTable compact table={{ columns: ["Section", "Figure", "Context"], rows: rep.flags.map((f: any) => [f.section_title, f.value, f.context]) }} />
              </Card>
            )}
            {ap.disclaimer && <p className="px-1 text-xs text-ink-2">{ap.disclaimer}</p>}
          </div>
        </div>
      </div>
    </Page>
  );
}
