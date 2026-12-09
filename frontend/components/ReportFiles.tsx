"use client";

import { FileSpreadsheet, FileText, Presentation } from "lucide-react";
import { cx } from "./ui";

export const TYPE_LABEL: Record<string, string> = {
  company: "Company deep dive", sector: "Sector research", comparison: "Competitor comparison", portfolio: "Portfolio research",
};

export function Files({ id, files, large }: { id: string; files: Record<string, string>; large?: boolean }) {
  const items = [
    { k: "pdf", label: "PDF", icon: FileText },
    { k: "pptx", label: "PPTX", icon: Presentation },
    { k: "xlsx", label: "XLSX", icon: FileSpreadsheet },
  ].filter((f) => files?.[f.k]);
  if (!items.length) return <span className="text-xs text-ink-3">{large ? "Documents are being rendered…" : "–"}</span>;
  return (
    <span className="inline-flex gap-1.5">
      {items.map(({ k, label, icon: Icon }) => (
        <a key={k} href={`/api/reports/${id}/download/${k}`}
          className={cx("inline-flex items-center gap-1 rounded border border-line-2 bg-surface hover:bg-page", large ? "h-9 px-3 text-sm font-medium" : "px-1.5 py-0.5 text-xs")}>
          <Icon className={large ? "h-4 w-4" : "h-3 w-3"} />{label}
        </a>
      ))}
    </span>
  );
}
