"use client";

import { signed } from "@/lib/format";

/** Diverging bars around zero for percentage changes. Value is always printed, so colour is never the only cue. */
export default function ChangeBars({ rows }: { rows: { label: string; value: number | null | undefined }[] }) {
  const valid = rows.filter((r) => typeof r.value === "number");
  if (!valid.length) return <div className="py-4 text-sm text-ink-2">No data.</div>;
  const max = Math.max(...valid.map((r) => Math.abs(r.value as number)), 0.5);
  return (
    <ul className="space-y-1">
      {valid.map((r) => {
        const v = r.value as number;
        const w = (Math.abs(v) / max) * 50;
        return (
          <li key={r.label} className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)_3.5rem] items-center gap-2 text-xs" title={`${r.label}: ${signed(v)}`}>
            <span className="truncate text-ink-2">{r.label}</span>
            <span className="relative h-3">
              <span className="absolute inset-y-0 left-1/2 w-px bg-line-2" />
              <span className="absolute inset-y-0.5 rounded-sm"
                style={{ left: v >= 0 ? "50%" : `${50 - w}%`, width: `${Math.max(w, 0.5)}%`, background: v >= 0 ? "#0aac23" : "#ec4647" }} />
            </span>
            <span className={`text-right tnum ${v > 0 ? "text-pos" : v < 0 ? "text-neg" : "text-ink-2"}`}>{signed(v)}</span>
          </li>
        );
      })}
    </ul>
  );
}
