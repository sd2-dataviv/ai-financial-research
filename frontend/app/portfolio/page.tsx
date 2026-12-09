"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus, Trash2, Upload } from "lucide-react";
import Link from "next/link";
import { useRef, useState } from "react";
import { api, del, post, put } from "@/lib/api";
import { indian, inr, inrCompact, pct, signed, toneOf } from "@/lib/format";
import AllocationBars from "@/components/AllocationBars";
import StockSearch from "@/components/StockSearch";
import { Button, Card, cx, Empty, ErrorBox, Field, inputBase, inputCls, Page, Spinner, Stat } from "@/components/ui";

type Form = { id?: number; symbol: string; name?: string; quantity: string; avg_price: string; buy_date: string; notes: string };
const EMPTY: Form = { symbol: "", quantity: "", avg_price: "", buy_date: "", notes: "" };

export default function PortfolioPage() {
  const qc = useQueryClient();
  const port = useQuery({ queryKey: ["portfolio"], queryFn: () => api("/portfolio") });
  const [form, setForm] = useState<Form | null>(null);
  const [importMsg, setImportMsg] = useState<any>(null);
  const [mode, setMode] = useState<"merge" | "replace">("merge");
  const fileRef = useRef<HTMLInputElement>(null);
  const refresh = () => { qc.invalidateQueries({ queryKey: ["portfolio"] }); qc.invalidateQueries({ queryKey: ["dashboard"] }); };

  const save = useMutation({
    mutationFn: (f: Form) => {
      const body = { symbol: f.symbol, quantity: Number(f.quantity), avg_price: Number(f.avg_price), buy_date: f.buy_date || null, notes: f.notes || null };
      return f.id ? put(`/portfolio/holdings/${f.id}`, body) : post("/portfolio/holdings", body);
    },
    onSuccess: () => { setForm(null); refresh(); },
  });
  const upload = useMutation({
    mutationFn: async (file: File) => {
      const fd = new FormData();
      fd.append("file", file);
      return api(`/portfolio/import?mode=${mode}`, { method: "POST", body: fd });
    },
    onSuccess: (r) => { setImportMsg(r); refresh(); },
  });

  const d = port.data;
  const t = d?.totals;

  return (
    <Page title="Portfolio" subtitle="Holdings valued at the latest close. Holdings are monitored daily for news, filings and signals."
      actions={<>
        <select className={cx(inputBase, "w-auto")} value={mode} onChange={(e) => setMode(e.target.value as any)} title="How imported rows combine with current holdings">
          <option value="merge">Import: update matching, add new</option>
          <option value="replace">Import: replace all holdings</option>
        </select>
        <input ref={fileRef} type="file" accept=".csv,text/csv" className="hidden"
          onChange={(e) => { const f = e.target.files?.[0]; if (f) upload.mutate(f); e.target.value = ""; }} />
        <Button onClick={() => fileRef.current?.click()} loading={upload.isPending}><Upload className="h-4 w-4" />Import CSV</Button>
        <Button variant="primary" onClick={() => setForm({ ...EMPTY })}><Plus className="h-4 w-4" />Add holding</Button>
      </>}>
      <ErrorBox error={upload.error} />
      {importMsg && (
        <div className="mb-4 rounded-md border border-line bg-surface px-3 py-2 text-sm">
          Imported {importMsg.imported.length} holding{importMsg.imported.length === 1 ? "" : "s"}.
          {importMsg.errors.length > 0 && <span className="text-neg"> Skipped: {importMsg.errors.join("; ")}</span>}
          <button className="ml-2 text-xs text-ink-2 underline" onClick={() => setImportMsg(null)}>Dismiss</button>
        </div>
      )}

      {form && (
        <Card className="mb-4" title={form.id ? `Edit ${form.symbol}` : "Add holding"}>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-[2fr_1fr_1fr_1fr]">
            <Field label="Company">
              {form.id ? <input className={inputCls} value={form.symbol} disabled /> :
                <StockSearch clearOnPick={false} onPick={(h) => setForm({ ...form, symbol: h.symbol, name: h.name })} placeholder={form.symbol || "Search…"} />}
            </Field>
            <Field label="Quantity"><input className={inputCls} type="number" min="0" step="any" value={form.quantity} onChange={(e) => setForm({ ...form, quantity: e.target.value })} /></Field>
            <Field label="Average buy price (₹)"><input className={inputCls} type="number" min="0" step="any" value={form.avg_price} onChange={(e) => setForm({ ...form, avg_price: e.target.value })} /></Field>
            <Field label="Buy date (optional)"><input className={inputCls} type="date" value={form.buy_date} onChange={(e) => setForm({ ...form, buy_date: e.target.value })} /></Field>
          </div>
          <div className="mt-3"><Field label="Notes (optional)"><input className={inputCls} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} /></Field></div>
          <div className="mt-3 flex items-center gap-2">
            <Button variant="primary" onClick={() => save.mutate(form)} loading={save.isPending}
              disabled={!form.symbol || !(Number(form.quantity) > 0) || !(Number(form.avg_price) > 0)}>Save</Button>
            <Button variant="ghost" onClick={() => setForm(null)}>Cancel</Button>
            <ErrorBox error={save.error} />
          </div>
        </Card>
      )}

      {port.isLoading ? <Spinner label="Valuing holdings…" /> : port.error ? <ErrorBox error={port.error} /> : !d?.positions?.length ? (
        <Card><Empty>
          No holdings yet. Add them one by one, or import a CSV: a Zerodha Console holdings export works, as does any file with
          <code className="mx-1 rounded bg-page px-1">symbol,quantity,avg_price</code> columns.
        </Empty></Card>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
            <Stat label="Current value" value={<span className="tnum">{inrCompact(t.value)}</span>} sub={`${t.positions} positions`} />
            <Stat label="Invested" value={<span className="tnum">{inrCompact(t.cost)}</span>} />
            <Stat label="Unrealised P&L" value={<span className={`tnum ${toneOf(t.pnl)}`}>{inrCompact(t.pnl)}</span>} sub={signed(t.pnl_pct)} subTone={toneOf(t.pnl)} />
            <Stat label="Day P&L" value={<span className={`tnum ${toneOf(t.day_pnl)}`}>{inrCompact(t.day_pnl)}</span>} sub={signed(t.day_pnl_pct)} subTone={toneOf(t.day_pnl)} />
            <Stat label="Concentration" value={<span className="tnum">{pct(d.concentration.top1_pct)}</span>}
              sub={`Largest position · top 3 = ${pct(d.concentration.top3_pct)}`} />
          </div>

          <div className="mt-4 grid grid-cols-1 gap-4 2xl:grid-cols-[minmax(0,1fr)_360px]">
            <Card title="Holdings" pad={false}>
              <div className="overflow-x-auto">
                <table className="w-full text-sm tnum">
                  <thead><tr className="text-xs text-ink-2">
                    {["Company", "Qty", "Avg price", "Last close", "Day", "Value", "P&L", "P&L %", "Weight", ""].map((h, i) => (
                      <th key={i} className={cx("px-3 py-2 font-medium", i === 0 ? "text-left" : "text-right")}>{h}</th>
                    ))}
                  </tr></thead>
                  <tbody>
                    {d.positions.map((p: any) => (
                      <tr key={p.id} className="border-t border-line hover:bg-page">
                        <td className="px-3 py-2">
                          <Link href={`/analysis/${p.symbol}`} className="font-medium hover:text-accent">{p.symbol}</Link>
                          <div className="max-w-[220px] truncate text-xs text-ink-2">{p.name} · {p.sector}</div>
                        </td>
                        <td className="px-3 text-right">{indian(p.quantity, p.quantity % 1 ? 2 : 0)}</td>
                        <td className="px-3 text-right">{inr(p.avg_price)}</td>
                        <td className="px-3 text-right">{inr(p.price)}</td>
                        <td className={`px-3 text-right ${toneOf(p.day_change_pct)}`}>{signed(p.day_change_pct)}</td>
                        <td className="px-3 text-right">{inr(p.value, 0)}</td>
                        <td className={`px-3 text-right ${toneOf(p.pnl)}`}>{inr(p.pnl, 0)}</td>
                        <td className={`px-3 text-right ${toneOf(p.pnl_pct)}`}>{signed(p.pnl_pct)}</td>
                        <td className="px-3 text-right">{pct(p.weight_pct)}</td>
                        <td className="whitespace-nowrap px-3 text-right">
                          <button className="mr-2 text-ink-3 hover:text-accent" aria-label={`Edit ${p.symbol}`}
                            onClick={() => setForm({ id: p.id, symbol: p.symbol, quantity: String(p.quantity), avg_price: String(p.avg_price), buy_date: p.buy_date || "", notes: p.notes || "" })}>
                            <Pencil className="h-3.5 w-3.5" />
                          </button>
                          <button className="text-ink-3 hover:text-neg" aria-label={`Delete ${p.symbol}`}
                            onClick={async () => { if (confirm(`Remove ${p.symbol} from the portfolio?`)) { await del(`/portfolio/holdings/${p.id}`); refresh(); } }}>
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="border-t border-line px-3 py-2 text-[11px] text-ink-2">Prices are end-of-day or delayed closes from Yahoo Finance.</p>
            </Card>
            <Card title="Sector allocation">
              <AllocationBars rows={d.allocation} />
              <p className="mt-2 text-xs text-ink-2">Largest sector: {pct(d.concentration.largest_sector_pct)} of value.</p>
            </Card>
          </div>
        </>
      )}
    </Page>
  );
}
