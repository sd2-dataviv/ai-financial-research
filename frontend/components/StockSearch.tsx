"use client";

import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { cx, inputCls } from "./ui";

export type Hit = { symbol: string; name: string; sector?: string | null; score: number };

/** Company typeahead over the NSE symbol master (fuzzy on name, exact on ticker). */
export default function StockSearch({ onPick, placeholder = "Search company or NSE symbol…", autoFocus, clearOnPick = true }:
  { onPick: (h: Hit) => void; placeholder?: string; autoFocus?: boolean; clearOnPick?: boolean }) {
  const [q, setQ] = useState("");
  const [debounced, setDebounced] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const t = setTimeout(() => setDebounced(q.trim()), 180);
    return () => clearTimeout(t);
  }, [q]);
  useEffect(() => {
    const close = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  const { data = [] } = useQuery<Hit[]>({
    queryKey: ["search", debounced],
    queryFn: () => api(`/stocks/search?q=${encodeURIComponent(debounced)}&limit=8`),
    enabled: debounced.length >= 2,
  });

  const pick = (h: Hit) => {
    onPick(h);
    setQ(clearOnPick ? "" : `${h.symbol} · ${h.name}`);
    setOpen(false);
  };

  return (
    <div ref={box} className="relative">
      <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-ink-3" />
      <input
        className={cx(inputCls, "pl-8")} value={q} placeholder={placeholder} autoFocus={autoFocus}
        onChange={(e) => { setQ(e.target.value); setOpen(true); setActive(0); }}
        onFocus={() => setOpen(true)}
        onKeyDown={(e) => {
          if (!open || !data.length) return;
          if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(a + 1, data.length - 1)); }
          if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)); }
          if (e.key === "Enter") { e.preventDefault(); pick(data[active]); }
          if (e.key === "Escape") setOpen(false);
        }}
      />
      {open && debounced.length >= 2 && data.length > 0 && (
        <ul className="absolute z-20 mt-1 max-h-80 w-full overflow-auto rounded-md border border-line bg-surface py-1 shadow-lg">
          {data.map((h, i) => (
            <li key={h.symbol}>
              <button type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => pick(h)} onMouseEnter={() => setActive(i)}
                className={cx("flex w-full items-baseline gap-2 px-3 py-1.5 text-left text-sm", i === active && "bg-accent-soft")}>
                <span className="w-24 shrink-0 font-medium">{h.symbol}</span>
                <span className="flex-1 truncate text-ink-2">{h.name}</span>
                {h.sector && <span className="shrink-0 text-[11px] text-ink-3">{h.sector}</span>}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
