"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Plus, RefreshCw, Trash2, XCircle } from "lucide-react";
import { useState } from "react";
import { api, del, post, put } from "@/lib/api";
import { Badge, Button, Card, cx, ErrorBox, Field, inputCls, Page, Spinner } from "@/components/ui";

export default function SettingsPage() {
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => api("/settings") });
  if (settings.isLoading) return <Page title="Settings"><Spinner /></Page>;
  if (settings.error) return <Page title="Settings"><ErrorBox error={settings.error} /></Page>;
  return (
    <Page title="Settings" subtitle="AI model, monitoring thresholds, alert rules, sectors and reference data.">
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <LLMSettings initial={settings.data.llm} />
        <MonitoringSettings initial={settings.data.monitoring} />
        <div className="xl:col-span-2"><Rules /></div>
        <CustomSectors />
        <ReferenceData />
      </div>
    </Page>
  );
}

const OLLAMA = { provider: "ollama", url: "http://localhost:11434", model: "gpt-oss:20b", embed_model: "bge-m3", num_ctx: 16384 };
const INSTAVIV = { provider: "openai", url: "https://llm.instavivai.com/v1", model: "gpt-oss:20b", embed_model: "auto", num_ctx: 4096 };

function LLMSettings({ initial }: { initial: any }) {
  const qc = useQueryClient();
  const [v, setV] = useState(initial);
  const body = () => ({ ...v, num_ctx: Number(v.num_ctx), max_tokens: Number(v.max_tokens) });
  const isApi = v.provider === "openai";
  // The stored key is never sent back to the page; an empty box keeps it.
  const save = useMutation({ mutationFn: () => put("/settings/llm", body()), onSuccess: (saved) => { setV(saved); qc.invalidateQueries({ queryKey: ["settings"] }); qc.invalidateQueries({ queryKey: ["health"] }); } });
  const test = useMutation({ mutationFn: () => post("/settings/llm/test", body()) });
  const t = test.data;
  return (
    <Card title="AI model">
      {isApi && !v.api_key_set && (
        <p className="mb-3 rounded-md border border-line bg-page px-3 py-2 text-sm">
          No API key is set yet, so research, news classification and the daily brief cannot run. Create a key in the platform under Settings → API Keys, paste it below and press Save.
        </p>
      )}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field label="Provider">
          <select className={inputCls} value={v.provider} onChange={(e) => { const p = e.target.value; test.reset(); setV({ ...v, api_key: "", ...(p === initial.provider ? { provider: p, url: initial.url, model: initial.model, embed_model: initial.embed_model, num_ctx: initial.num_ctx } : p === "openai" ? INSTAVIV : OLLAMA) }); }}>
            <option value="openai">INSTAVIV LLM API (OpenAI-compatible)</option>
            <option value="ollama">Ollama server</option>
          </select>
        </Field>
        {isApi && (
          <Field label="API key" hint={v.api_key_set ? "A key is saved. Leave empty to keep it." : "Stored on the server and never shown again."}>
            <input className={inputCls} type="password" autoComplete="new-password" value={v.api_key ?? ""} placeholder={v.api_key_set ? "••••••••" : ""} onChange={(e) => setV({ ...v, api_key: e.target.value })} />
          </Field>
        )}
        <Field label={isApi ? "Base URL" : "Ollama URL"}><input className={inputCls} value={v.url} onChange={(e) => setV({ ...v, url: e.target.value })} /></Field>
        <Field label="Model" hint="Writes reports, classifies news and plans research.">
          {t?.models?.length ? (
            <select className={inputCls} value={v.model} onChange={(e) => setV({ ...v, model: e.target.value })}>
              {[...new Set([v.model, ...t.models])].map((m: string) => <option key={m}>{m}</option>)}
            </select>
          ) : <input className={inputCls} value={v.model} onChange={(e) => setV({ ...v, model: e.target.value })} />}
        </Field>
        <Field label="Embedding model" hint="Groups related news stories."><input className={inputCls} value={v.embed_model} onChange={(e) => setV({ ...v, embed_model: e.target.value })} /></Field>
        {isApi && (
          <Field label="Longest answer (tokens)" hint="The INSTAVIV API allows up to 2048."><input className={inputCls} type="number" step={256} value={v.max_tokens} onChange={(e) => setV({ ...v, max_tokens: e.target.value })} /></Field>
        )}
          <Field label="Context window (tokens)" hint={isApi ? "What the server gives this model. Prompts too long for it go to the API's auto model." : undefined}><input className={inputCls} type="number" step={1024} value={v.num_ctx} onChange={(e) => setV({ ...v, num_ctx: e.target.value })} /></Field>
        <Field label="Reasoning effort" hint={isApi ? "Only used if the API supports it. The INSTAVIV API does not." : "For gpt-oss models. Higher is slower."}>
          <select className={inputCls} value={v.think} onChange={(e) => setV({ ...v, think: e.target.value })}>
            <option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option>
          </select>
        </Field>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button onClick={() => test.mutate()} loading={test.isPending}>Test connection</Button>
        <Button variant="primary" onClick={() => save.mutate()} loading={save.isPending}>Save</Button>
        {save.isSuccess && <span className="text-xs text-pos">Saved</span>}
      </div>
      {t && (
        <div className="mt-3 space-y-1 rounded-md border border-line bg-page p-3 text-sm">
          <Row ok={!t.error || !!t.models} label={`Server ${t.url}`} />
          {t.provider === "openai" ? (
            <>
              {t.answered_by && <Row ok label={t.answered_by === t.model ? `Model ${t.model}` : `Asked for ${t.model}; the server answered with ${t.answered_by}`} />}
              {t.embed_model_available != null && <Row ok={t.embed_model_available} label={`Embedding model ${v.embed_model}`} />}
            </>
          ) : (
            <>
              <Row ok={t.model_available} label={`Model ${t.model} ${t.model_available ? "installed" : "not found"}`} />
              <Row ok={t.embed_model_available} label={`Embedding model ${v.embed_model} ${t.embed_model_available ? "installed" : "not found"}`} />
            </>
          )}
          {t.reply != null && <Row ok={!!t.reply} label={`Test reply: “${t.reply}”`} />}
          {t.error && <p className="text-xs text-neg">{t.error}</p>}
        </div>
      )}
      <ErrorBox error={test.error || save.error} />
    </Card>
  );
}

function Row({ ok, label }: { ok: boolean; label: string }) {
  return <div className="flex items-center gap-1.5">{ok ? <CheckCircle2 className="h-4 w-4 text-good" /> : <XCircle className="h-4 w-4 text-critical" />}<span>{label}</span></div>;
}

const THRESHOLDS: { k: string; label: string; hint: string; step?: number }[] = [
  { k: "move_sigma", label: "Big move (standard deviations)", hint: "Daily move larger than N times the stock's usual volatility.", step: 0.1 },
  { k: "volume_multiple", label: "Volume spike (x 20-day average)", hint: "", step: 0.1 },
  { k: "gap_pct", label: "Opening gap (%)", hint: "", step: 0.5 },
  { k: "rsi_high", label: "RSI overbought at", hint: "" },
  { k: "rsi_low", label: "RSI oversold at", hint: "" },
  { k: "event_days_ahead", label: "Upcoming events window (days)", hint: "" },
  { k: "news_lookback_days", label: "News lookback (days)", hint: "" },
  { k: "cluster_similarity", label: "Story grouping: strong match (0–1)", hint: "Headlines this similar are grouped as one event.", step: 0.01 },
  { k: "cluster_min_similarity", label: "Story grouping: minimum similarity (0–1)", hint: "Below this, stories are never grouped.", step: 0.01 },
  { k: "cluster_word_overlap", label: "Story grouping: shared distinctive words (0–1)", hint: "Between the two similarities, stories must also share rare words (names, places).", step: 0.05 },
];

function MonitoringSettings({ initial }: { initial: any }) {
  const qc = useQueryClient();
  const [v, setV] = useState<any>(initial);
  const save = useMutation({ mutationFn: () => put("/settings/monitoring", Object.fromEntries(Object.entries(v).map(([k, x]) => [k, Number(x)]))), onSuccess: () => qc.invalidateQueries({ queryKey: ["settings"] }) });
  return (
    <Card title="Monitoring thresholds">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        {THRESHOLDS.filter((t) => t.k in v).map((t) => (
          <Field key={t.k} label={t.label} hint={t.hint || undefined}>
            <input className={inputCls} type="number" step={t.step ?? 1} value={v[t.k]} onChange={(e) => setV({ ...v, [t.k]: e.target.value })} />
          </Field>
        ))}
      </div>
      <div className="mt-3 flex items-center gap-2">
        <Button variant="primary" onClick={() => save.mutate()} loading={save.isPending}>Save</Button>
        {save.isSuccess && <span className="text-xs text-pos">Saved</span>}
        <ErrorBox error={save.error} />
      </div>
    </Card>
  );
}

const SCOPES = [{ id: "all", label: "Holdings + watchlist" }, { id: "holdings", label: "Holdings only" }, { id: "watchlist", label: "Watchlist only" }];

function Rules() {
  const qc = useQueryClient();
  const rules = useQuery({ queryKey: ["rules"], queryFn: () => api("/alerts/rules/all") });
  const kinds = useQuery({ queryKey: ["rule-kinds"], queryFn: () => api("/alerts/rules/kinds"), staleTime: Infinity });
  const [draft, setDraft] = useState<any | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["rules"] });
  const save = useMutation({
    mutationFn: (r: any) => (r.id ? put(`/alerts/rules/${r.id}`, r) : post("/alerts/rules", r)),
    onSuccess: () => { setDraft(null); refresh(); },
  });

  const describe = (r: any) => {
    const p = r.params || {};
    if (r.kind === "news_severity") return `News rated ${p.min_severity} or higher`;
    if (r.kind === "signal") return `Signals: ${(p.kinds || []).map((k: string) => k.replace(/_/g, " ")).join(", ")}`;
    if (r.kind === "event_upcoming") return `${(p.event_types || []).map((k: string) => k.replace(/_/g, " ")).join(" / ")} within ${p.days} days`.replace(/^\w/, (c) => c.toUpperCase());
    if (r.kind === "shareholding_change") return `Promoter holding moves ≥ ${p.min_change_pct_points} percentage points`;
    return JSON.stringify(p);
  };

  return (
    <Card title={<span id="rules">Alert rules</span>} action={<Button size="sm" onClick={() => setDraft({ name: "", kind: "news_severity", params: { min_severity: "important" }, scope: "all", enabled: true })}><Plus className="h-3.5 w-3.5" />Add rule</Button>} pad={false}>
      {rules.isLoading ? <div className="px-4"><Spinner /></div> : (
        <table className="w-full text-sm">
          <thead><tr className="text-xs text-ink-2"><th className="px-4 py-2 text-left font-medium">On</th><th className="px-2 py-2 text-left font-medium">Rule</th><th className="px-2 py-2 text-left font-medium">Condition</th><th className="px-2 py-2 text-left font-medium">Applies to</th><th /></tr></thead>
          <tbody>
            {rules.data?.map((r: any) => (
              <tr key={r.id} className="border-t border-line hover:bg-page">
                <td className="px-4 py-2"><input type="checkbox" checked={r.enabled} aria-label={`Enable ${r.name}`} onChange={(e) => save.mutate({ ...r, enabled: e.target.checked })} /></td>
                <td className="px-2"><button className="text-left font-medium hover:text-accent" onClick={() => setDraft({ ...r })}>{r.name}</button></td>
                <td className="px-2 text-xs text-ink-2">{describe(r)}</td>
                <td className="px-2"><Badge>{SCOPES.find((s) => s.id === r.scope)?.label}</Badge></td>
                <td className="px-4 text-right"><button className="text-ink-3 hover:text-neg" aria-label={`Delete ${r.name}`} onClick={async () => { await del(`/alerts/rules/${r.id}`); refresh(); }}><Trash2 className="h-4 w-4" /></button></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {draft && kinds.data && (
        <div className="space-y-3 border-t border-line bg-page p-4">
          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            <Field label="Name"><input className={inputCls} value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} /></Field>
            <Field label="Type">
              <select className={inputCls} value={draft.kind} onChange={(e) => {
                const k = e.target.value;
                const defaults: Record<string, any> = { news_severity: { min_severity: "important" }, signal: { kinds: [] }, event_upcoming: { days: 3, event_types: ["board_meeting"] }, shareholding_change: { min_change_pct_points: 0.5 } };
                setDraft({ ...draft, kind: k, params: defaults[k] });
              }}>
                {Object.entries(kinds.data).map(([k, d]: any) => <option key={k} value={k}>{d.label}</option>)}
              </select>
            </Field>
            <Field label="Applies to">
              <select className={inputCls} value={draft.scope} onChange={(e) => setDraft({ ...draft, scope: e.target.value })}>{SCOPES.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}</select>
            </Field>
          </div>
          <RuleParams kind={draft.kind} spec={kinds.data[draft.kind]?.params} params={draft.params} onChange={(p) => setDraft({ ...draft, params: p })} />
          <div className="flex items-center gap-2">
            <Button variant="primary" onClick={() => save.mutate(draft)} loading={save.isPending} disabled={!draft.name.trim()}>Save rule</Button>
            <Button variant="ghost" onClick={() => setDraft(null)}>Cancel</Button>
            <ErrorBox error={save.error} />
          </div>
        </div>
      )}
    </Card>
  );
}

function RuleParams({ spec, params, onChange }: { kind: string; spec: Record<string, any>; params: any; onChange: (p: any) => void }) {
  if (!spec) return null;
  return (
    <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
      {Object.entries(spec).map(([k, s]) => {
        const lab = k.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
        if (s === "number") return <Field key={k} label={lab}><input className={inputCls} type="number" step="any" value={params[k] ?? ""} onChange={(e) => onChange({ ...params, [k]: Number(e.target.value) })} /></Field>;
        if (Array.isArray(s) && Array.isArray(params[k])) {
          return (
            <Field key={k} label={lab}>
              <div className="flex flex-wrap gap-1.5">
                {s.map((opt: string) => {
                  const on = params[k].includes(opt);
                  return <button type="button" key={opt} onClick={() => onChange({ ...params, [k]: on ? params[k].filter((x: string) => x !== opt) : [...params[k], opt] })}
                    className={cx("rounded-full border px-2 py-0.5 text-xs", on ? "border-accent bg-accent-soft text-accent-strong" : "border-line-2 text-ink-2")}>{opt.replace(/_/g, " ")}</button>;
                })}
              </div>
            </Field>
          );
        }
        if (Array.isArray(s)) return <Field key={k} label={lab}><select className={inputCls} value={params[k] ?? s[0]} onChange={(e) => onChange({ ...params, [k]: e.target.value })}>{s.map((o: string) => <option key={o}>{o}</option>)}</select></Field>;
        return null;
      })}
    </div>
  );
}

function CustomSectors() {
  const qc = useQueryClient();
  const sectors = useQuery({ queryKey: ["sectors"], queryFn: () => api("/sectors") });
  const [edit, setEdit] = useState<{ slug?: string; name: string; symbols: string; description: string } | null>(null);
  const [result, setResult] = useState<any>(null);
  const save = useMutation({
    mutationFn: (e: NonNullable<typeof edit>) => {
      const body = { name: e.name, description: e.description || null, symbols: e.symbols.split(/[\s,]+/).map((s) => s.trim().toUpperCase()).filter(Boolean) };
      return e.slug ? put(`/sectors/${e.slug}`, body) : post("/sectors", body);
    },
    onSuccess: (r) => { setResult(r); setEdit(null); qc.invalidateQueries({ queryKey: ["sectors"] }); },
  });
  const custom = sectors.data?.filter((s: any) => s.source === "custom") ?? [];
  return (
    <Card title="Custom sectors" action={<Button size="sm" onClick={() => setEdit({ name: "", symbols: "", description: "" })}><Plus className="h-3.5 w-3.5" />New sector</Button>}>
      <p className="mb-3 text-xs text-ink-2">Nifty sectors follow the official index constituents. Create your own groups (for example Defence or Chemicals) for sector research; they are benchmarked against the Nifty 500.</p>
      <ul className="divide-y divide-line rounded-md border border-line">
        {custom.length === 0 && <li className="px-3 py-2 text-sm text-ink-2">No custom sectors.</li>}
        {custom.map((s: any) => (
          <li key={s.slug} className="flex items-center gap-2 px-3 py-2 text-sm">
            <span className="flex-1 font-medium">{s.name}</span><span className="text-xs text-ink-2">{s.members} companies</span>
            <Button size="sm" variant="ghost" onClick={async () => {
              const d = await api(`/sectors/${s.slug}`);
              setEdit({ slug: s.slug, name: s.name, description: s.description || "", symbols: d.members.map((m: any) => m.symbol).join(", ") });
            }}>Edit</Button>
            <button className="text-ink-3 hover:text-neg" aria-label={`Delete ${s.name}`} onClick={async () => { if (confirm(`Delete ${s.name}?`)) { await del(`/sectors/${s.slug}`); qc.invalidateQueries({ queryKey: ["sectors"] }); } }}><Trash2 className="h-4 w-4" /></button>
          </li>
        ))}
      </ul>
      {edit && (
        <div className="mt-3 space-y-3 rounded-md border border-line bg-page p-3">
          <Field label="Name"><input className={inputCls} value={edit.name} disabled={!!edit.slug} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
          <Field label="NSE symbols" hint="Comma or space separated, e.g. HAL, BEL, BDL, MAZDOCK"><textarea className={cx(inputCls, "h-20 py-2")} value={edit.symbols} onChange={(e) => setEdit({ ...edit, symbols: e.target.value })} /></Field>
          <Field label="Description (optional)"><input className={inputCls} value={edit.description} onChange={(e) => setEdit({ ...edit, description: e.target.value })} /></Field>
          <div className="flex gap-2"><Button variant="primary" onClick={() => save.mutate(edit)} loading={save.isPending} disabled={!edit.name.trim() || !edit.symbols.trim()}>Save</Button><Button variant="ghost" onClick={() => setEdit(null)}>Cancel</Button></div>
          <ErrorBox error={save.error} />
        </div>
      )}
      {result?.unknown_symbols?.length > 0 && <p className="mt-2 text-xs text-neg">Not recognised and skipped: {result.unknown_symbols.join(", ")}</p>}
    </Card>
  );
}

const SOURCES = [
  ["Symbol master", "NSE equity list (EQUITY_L.csv)"],
  ["Sector membership", "Nifty sector index constituent files (niftyindices.com)"],
  ["Prices, statements, profile", "Yahoo Finance (end-of-day, adjusted)"],
  ["Filings, results, board meetings, shareholding", "NSE public RSS feeds"],
  ["News", "Google News RSS, Economic Times, Livemint, Moneycontrol"],
  ["Regulators", "SEBI and RBI press release feeds"],
];

function ReferenceData() {
  const qc = useQueryClient();
  const health = useQuery({ queryKey: ["health"], queryFn: () => api("/health") });
  const refresh = useMutation({ mutationFn: () => post("/settings/refresh-reference-data"), onSuccess: () => { qc.invalidateQueries({ queryKey: ["health"] }); qc.invalidateQueries({ queryKey: ["sectors"] }); } });
  return (
    <Card title="Reference data and sources">
      <div className="mb-3 flex flex-wrap gap-2 text-sm">
        <Badge>{health.data?.data?.companies ?? "…"} companies</Badge><Badge>{health.data?.data?.sectors ?? "…"} sectors</Badge>
      </div>
      <table className="mb-3 w-full text-xs">
        <tbody>{SOURCES.map(([a, b]) => <tr key={a} className="border-t border-line"><td className="py-1.5 pr-3 text-ink-2">{a}</td><td className="py-1.5">{b}</td></tr>)}</tbody>
      </table>
      <Button onClick={() => refresh.mutate()} loading={refresh.isPending}><RefreshCw className="h-4 w-4" />Refresh symbols and sectors</Button>
      {refresh.data && <p className="mt-2 text-xs text-pos">Updated: {refresh.data.companies} companies, {JSON.stringify(refresh.data.sectors)} sector memberships.</p>}
      <ErrorBox error={refresh.error} />
      <p className="mt-2 text-[11px] text-ink-2">All sources are free and public. Data can be delayed; verify important figures at the original source before acting on them.</p>
    </Card>
  );
}
