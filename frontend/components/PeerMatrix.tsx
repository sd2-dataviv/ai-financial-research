"use client";

import Link from "next/link";
import { crore, pct, times } from "@/lib/format";
import { cx } from "./ui";

const fmtUnit = (v: any, unit: string) => (unit === "INR_CR" ? crore(v) : unit === "pct" ? pct(v) : unit === "x" ? times(v, 1) : v ?? "–");

/** Peer matrix with medians and ranks. The focus company's row is highlighted; rank 1 cells get a marker. */
export default function PeerMatrix({ matrix }: { matrix: any }) {
  if (!matrix?.rows?.length) return <div className="py-4 text-sm text-ink-2">No peers with data.</div>;
  const cols = matrix.columns as { id: string; label: string; unit: string }[];
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-xs tnum">
        <thead>
          <tr>
            <th className="sticky left-0 border-b border-line-2 bg-surface px-2 py-1.5 text-left font-medium text-ink-2">Company</th>
            {cols.map((c) => <th key={c.id} className="border-b border-line-2 px-2 py-1.5 text-right font-medium text-ink-2">{c.label}</th>)}
          </tr>
        </thead>
        <tbody>
          {matrix.rows.map((r: any) => {
            const focus = r.symbol === matrix.focus;
            return (
              <tr key={r.symbol} className={cx(focus ? "bg-accent-soft font-medium" : "hover:bg-page")}>
                <td className={cx("sticky left-0 border-b border-line px-2 py-1.5", focus ? "bg-accent-soft" : "bg-surface")}>
                  <Link href={`/analysis/${r.symbol}`} className="hover:text-accent">{r.symbol}</Link>
                </td>
                {cols.map((c) => {
                  const rk = matrix.ranks?.[r.symbol]?.[c.id];
                  return (
                    <td key={c.id} className="border-b border-line px-2 py-1.5 text-right whitespace-nowrap" title={rk ? `Rank ${rk.rank} of ${rk.of}` : undefined}>
                      {fmtUnit(r[c.id], c.unit)}{rk?.rank === 1 && rk.of > 1 && <span className="ml-0.5 text-pos" aria-label="best among peers">▲</span>}
                    </td>
                  );
                })}
              </tr>
            );
          })}
          <tr className="text-ink-2">
            <td className="sticky left-0 bg-surface px-2 py-1.5 italic">Median</td>
            {cols.map((c) => <td key={c.id} className="px-2 py-1.5 text-right italic">{fmtUnit(matrix.medians?.[c.id], c.unit)}</td>)}
          </tr>
        </tbody>
      </table>
      <p className="mt-1.5 text-[11px] text-ink-2">{matrix.note} ▲ marks the best value on a measure.</p>
    </div>
  );
}
