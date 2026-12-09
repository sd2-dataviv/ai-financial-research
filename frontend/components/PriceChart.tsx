"use client";

import {
  CandlestickSeries, ColorType, createChart, CrosshairMode, HistogramSeries, LineSeries, LineStyle,
  type IChartApi, type MouseEventParams, type Time,
} from "lightweight-charts";
import { useEffect, useRef, useState } from "react";
import { indian } from "@/lib/format";

export type Bar = {
  time: string; open: number | null; high: number | null; low: number | null; close: number | null; volume: number | null;
  sma20: number | null; sma50: number | null; sma200: number | null; rsi14: number | null;
  macd: number | null; signal: number | null; hist: number | null; bb_upper: number | null; bb_lower: number | null;
};

// Series colours from the validated palette, fixed per entity (never re-ordered by what is toggled on).
const C = { sma20: "#257de0", sma50: "#f47230", sma200: "#6a4ce2", bb: "#9c9c9c", up: "#008a17", down: "#ec4647", rsi: "#257de0", macd: "#257de0", signal: "#f47230" };
const INK2 = "#666666";

type Legend = { time?: string; o?: number | null; h?: number | null; l?: number | null; c?: number | null; v?: number | null; sma20?: number | null; sma50?: number | null; sma200?: number | null; rsi?: number | null; macd?: number | null; signal?: number | null };

export default function PriceChart({ bars, showBB }: { bars: Bar[]; showBB?: boolean }) {
  const el = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const [legend, setLegend] = useState<Legend>({});

  useEffect(() => {
    if (!el.current || !bars.length) return;
    const chart = createChart(el.current, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "#ffffff" }, textColor: INK2, fontSize: 11, panes: { separatorColor: "#e7e7e7", enableResize: true } },
      grid: { vertLines: { visible: false }, horzLines: { color: "#f0f0f0" } },
      rightPriceScale: { borderColor: "#e7e7e7" },
      timeScale: { borderColor: "#e7e7e7" },
      crosshair: { mode: CrosshairMode.Normal },
      localization: { priceFormatter: (p: number) => indian(p, 2) },
    });
    chartRef.current = chart;

    const ok = (b: Bar) => b.open != null && b.high != null && b.low != null && b.close != null;
    const line = (k: keyof Bar) => bars.filter((b) => b[k] != null).map((b) => ({ time: b.time as Time, value: b[k] as number }));

    const candles = chart.addSeries(CandlestickSeries, {
      upColor: C.up, downColor: C.down, borderUpColor: C.up, borderDownColor: C.down, wickUpColor: C.up, wickDownColor: C.down,
    });
    candles.setData(bars.filter(ok).map((b) => ({ time: b.time as Time, open: b.open!, high: b.high!, low: b.low!, close: b.close! })));

    const ma = (k: "sma20" | "sma50" | "sma200") => {
      const s = chart.addSeries(LineSeries, { color: C[k], lineWidth: 2, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
      s.setData(line(k));
    };
    ma("sma20"); ma("sma50"); ma("sma200");
    if (showBB) {
      for (const k of ["bb_upper", "bb_lower"] as const) {
        const s = chart.addSeries(LineSeries, { color: C.bb, lineWidth: 1, lineStyle: LineStyle.Dashed, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
        s.setData(line(k));
      }
    }

    const vol = chart.addSeries(HistogramSeries, { priceScaleId: "vol", priceFormat: { type: "volume" }, lastValueVisible: false, priceLineVisible: false });
    vol.priceScale().applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
    vol.setData(bars.filter((b) => b.volume != null).map((b) => ({
      time: b.time as Time, value: b.volume!, color: (b.close ?? 0) >= (b.open ?? 0) ? "rgba(0,138,23,0.25)" : "rgba(236,70,71,0.25)",
    })));

    const rsi = chart.addSeries(LineSeries, { color: C.rsi, lineWidth: 2, priceLineVisible: false, lastValueVisible: true }, 1);
    rsi.setData(line("rsi14"));
    rsi.createPriceLine({ price: 70, color: "#c2c2c2", lineStyle: LineStyle.Dashed, lineWidth: 1, axisLabelVisible: true, title: "" });
    rsi.createPriceLine({ price: 30, color: "#c2c2c2", lineStyle: LineStyle.Dashed, lineWidth: 1, axisLabelVisible: true, title: "" });

    const hist = chart.addSeries(HistogramSeries, { priceLineVisible: false, lastValueVisible: false }, 2);
    hist.setData(bars.filter((b) => b.hist != null).map((b) => ({ time: b.time as Time, value: b.hist!, color: b.hist! >= 0 ? "rgba(0,138,23,0.35)" : "rgba(236,70,71,0.35)" })));
    const macd = chart.addSeries(LineSeries, { color: C.macd, lineWidth: 2, priceLineVisible: false, lastValueVisible: false }, 2);
    macd.setData(line("macd"));
    const sig = chart.addSeries(LineSeries, { color: C.signal, lineWidth: 2, priceLineVisible: false, lastValueVisible: false }, 2);
    sig.setData(line("signal"));

    const panes = chart.panes();
    // price : RSI : MACD = 60 : 20 : 20 of the chart height (stretch factors survive auto-resizing)
    panes[0]?.setStretchFactor(3);
    panes[1]?.setStretchFactor(1);
    panes[2]?.setStretchFactor(1);
    chart.timeScale().fitContent();

    const byTime = new Map(bars.map((b) => [b.time, b]));
    const last = bars[bars.length - 1];
    const toLegend = (b?: Bar): Legend => b ? { time: b.time, o: b.open, h: b.high, l: b.low, c: b.close, v: b.volume, sma20: b.sma20, sma50: b.sma50, sma200: b.sma200, rsi: b.rsi14, macd: b.macd, signal: b.signal } : {};
    setLegend(toLegend(last));
    const onMove = (p: MouseEventParams<Time>) => {
      const t = typeof p.time === "string" ? p.time : undefined;
      setLegend(toLegend(t ? byTime.get(t) : last));
    };
    chart.subscribeCrosshairMove(onMove);
    return () => { chart.unsubscribeCrosshairMove(onMove); chart.remove(); chartRef.current = null; };
  }, [bars, showBB]);

  const f = (v?: number | null, d = 2) => (v == null ? "–" : indian(v, d));
  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs tnum">
        <span className="font-medium text-ink">{legend.time}</span>
        <span className="text-ink-2">O <b className="text-ink">{f(legend.o)}</b> H <b className="text-ink">{f(legend.h)}</b> L <b className="text-ink">{f(legend.l)}</b> C <b className="text-ink">{f(legend.c)}</b></span>
        <Key color={C.sma20} label="SMA 20" value={f(legend.sma20)} />
        <Key color={C.sma50} label="SMA 50" value={f(legend.sma50)} />
        <Key color={C.sma200} label="SMA 200" value={f(legend.sma200)} />
        {showBB && <Key color={C.bb} label="Bollinger (20, 2)" dashed />}
        <span className="text-ink-2">Vol <b className="text-ink">{legend.v == null ? "–" : indian(legend.v)}</b></span>
      </div>
      <div ref={el} className="h-[560px] w-full" />
      <div className="mt-1 flex flex-wrap gap-x-4 text-xs text-ink-2 tnum">
        <span>Middle pane: <Key color={C.rsi} label="RSI 14" value={f(legend.rsi, 1)} /> (dashed lines at 70 and 30)</span>
        <span>Bottom pane: <Key color={C.macd} label="MACD" value={f(legend.macd)} /> <Key color={C.signal} label="Signal" value={f(legend.signal)} /> with histogram</span>
      </div>
    </div>
  );
}

function Key({ color, label, value, dashed }: { color: string; label: string; value?: string; dashed?: boolean }) {
  return (
    <span className="inline-flex items-center gap-1 text-ink-2">
      <span className="inline-block w-3" style={{ borderTop: `2px ${dashed ? "dashed" : "solid"} ${color}` }} />
      {label}{value !== undefined && <b className="text-ink">{value}</b>}
    </span>
  );
}
