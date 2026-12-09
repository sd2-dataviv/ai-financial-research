"use client";

import { useQuery } from "@tanstack/react-query";
import { Bot, CalendarClock, Eye, FileText, LayoutDashboard, LineChart, Menu, Newspaper, Settings, Sparkles, Wallet, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { signOut } from "@/lib/platformAuth";
import { useAuth } from "./AuthGate";
import { cx } from "./ui";

const NAV = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/research", label: "AI Research", icon: Sparkles },
  { href: "/analysis", label: "Fundamental & Technical", icon: LineChart },
  { href: "/portfolio", label: "Portfolio", icon: Wallet },
  { href: "/watchlist", label: "Watchlist", icon: Eye },
  { href: "/news", label: "News Intelligence", icon: Newspaper },
  { href: "/agents", label: "AI Agents", icon: Bot },
  { href: "/automation", label: "Automation & Schedule", icon: CalendarClock },
  { href: "/reports", label: "Reports & Presentations", icon: FileText },
  { href: "/settings", label: "Settings", icon: Settings },
];

export default function Sidebar() {
  const path = usePathname();
  const health = useQuery({ queryKey: ["health"], queryFn: () => api("/health"), refetchInterval: 60_000 });
  const dash = useQuery({ queryKey: ["dashboard"], queryFn: () => api("/dashboard"), refetchInterval: 60_000 });
  const unread = dash.data?.unread_alerts ?? 0;
  const h = health.data;
  const auth = useAuth();
  const [open, setOpen] = useState(false);
  useEffect(() => setOpen(false), [path]);  // close the phone drawer after navigating

  return (
    <>
    {/* Below lg the sidebar is a drawer opened from this top bar. */}
    <header className="sticky top-0 z-30 flex items-center gap-3 border-b border-line bg-surface px-4 py-2.5 lg:hidden">
      <button className="-ml-1 rounded-md p-1.5 text-ink-2 hover:bg-page" aria-label="Open menu" aria-expanded={open} onClick={() => setOpen(true)}>
        <Menu className="h-5 w-5" />
      </button>
      <Link href="/" className="text-[15px] font-semibold tracking-tight">AI Stock Intelligence</Link>
      {unread > 0 && <Link href="/news?tab=alerts" className="ml-auto rounded-full bg-critical px-2 text-[11px] font-semibold text-white tnum" title={`${unread} unread alerts`}>{unread}</Link>}
    </header>
    {open && <div className="fixed inset-0 z-40 bg-black/30 lg:hidden" onClick={() => setOpen(false)} aria-hidden />}
    <aside className={cx("fixed inset-y-0 left-0 z-50 flex h-screen w-64 shrink-0 flex-col border-r border-line bg-surface transition-transform",
      "lg:sticky lg:top-0 lg:z-auto lg:w-60 lg:translate-x-0", open ? "translate-x-0 shadow-xl" : "-translate-x-full")}>
      <button className="absolute right-2 top-3 rounded-md p-1.5 text-ink-2 hover:bg-page lg:hidden" aria-label="Close menu" onClick={() => setOpen(false)}>
        <X className="h-4 w-4" />
      </button>
      <div className="px-4 pb-3 pt-4">
        <div className="text-[15px] font-semibold tracking-tight">AI Stock Intelligence</div>
        <div className="text-[11px] text-ink-2">NSE · BSE research &amp; monitoring</div>
      </div>
      <nav className="flex-1 space-y-0.5 overflow-y-auto px-2">
        {NAV.map(({ href, label, icon: Icon }) => {
          const active = href === "/" ? path === "/" : path.startsWith(href);
          return (
            <Link key={href} href={href}
              className={cx("flex items-center gap-2.5 rounded-md px-2.5 py-2 text-[13px]",
                active ? "bg-accent-soft font-medium text-accent-strong" : "text-ink-2 hover:bg-page hover:text-ink")}>
              <Icon className="h-4 w-4 shrink-0" />
              <span className="flex-1 truncate">{label}</span>
              {href === "/news" && unread > 0 && (
                <span className="rounded-full bg-critical px-1.5 text-[10px] font-semibold text-white tnum" title={`${unread} unread alerts`}>{unread}</span>
              )}
            </Link>
          );
        })}
      </nav>
      <div className="space-y-1 border-t border-line px-4 py-3 text-[11px] text-ink-2">
        <Health label="Database" ok={h?.db?.ok} loading={health.isLoading} />
        <Health label={`LLM ${h?.llm?.model ?? ""}`} ok={h?.llm?.ok && h?.llm?.model_available} loading={health.isLoading} />
        <Health label="Cache" ok={h?.redis?.ok} loading={health.isLoading} />
        {auth.mode === "signed-in" && (
          <div className="mt-2 flex items-center gap-2 border-t border-line pt-2">
            <span className="truncate" title={auth.user.email}>{auth.user.name || auth.user.email}</span>
            <button className="ml-auto shrink-0 text-accent hover:underline" onClick={() => signOut()}>Sign out</button>
          </div>
        )}
      </div>
    </aside>
    </>
  );
}

function Health({ label, ok, loading }: { label: string; ok?: boolean; loading: boolean }) {
  return (
    <div className="flex items-center gap-2">
      <span className={cx("h-1.5 w-1.5 rounded-full", loading ? "bg-ink-3" : ok ? "bg-good" : "bg-critical")} />
      <span className="truncate">{label}</span>
      <span className="ml-auto">{loading ? "…" : ok ? "OK" : "Down"}</span>
    </div>
  );
}
