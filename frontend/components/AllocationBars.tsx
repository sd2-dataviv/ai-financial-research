"use client";

import { Bar, BarChart, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { inrCompact } from "@/lib/format";

/** Sector allocation: one series, so one hue and no legend; each bar carries its value label. */
export default function AllocationBars({ rows }: { rows: { sector: string; value: number; weight_pct: number }[] }) {
  if (!rows.length) return <div className="py-4 text-sm text-ink-2">No priced holdings.</div>;
  const h = Math.max(140, rows.length * 30 + 20);
  return (
    <div style={{ height: h }}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={rows} layout="vertical" margin={{ top: 4, right: 48, bottom: 4, left: 4 }} barCategoryGap={6}>
          <XAxis type="number" hide domain={[0, "dataMax"]} />
          <YAxis type="category" dataKey="sector" width={130} tick={{ fontSize: 11, fill: "#666666" }} axisLine={false} tickLine={false} />
          <Tooltip cursor={{ fill: "#f6f7f9" }} formatter={(v: any, _n: any, item: any) => [`${Number(v).toFixed(1)}% · ${inrCompact(item?.payload?.value)}`, "Weight"]}
            contentStyle={{ fontSize: 12, borderRadius: 6, borderColor: "#e7e7e7" }} />
          <Bar dataKey="weight_pct" fill="#257de0" radius={[0, 4, 4, 0]} isAnimationActive={false}>
            <LabelList dataKey="weight_pct" position="right" formatter={(v: any) => `${Number(v).toFixed(1)}%`} style={{ fontSize: 11, fill: "#191919" }} />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
