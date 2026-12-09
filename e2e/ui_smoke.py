"""Browser smoke test of the running app (http://localhost:3000) with Playwright driving installed Edge."""
import os
import re
import sys
import time

from playwright.sync_api import sync_playwright

BASE = "http://localhost:3000"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui")
os.makedirs(OUT, exist_ok=True)
NAV = ["Dashboard", "AI Research", "Fundamental & Technical", "Portfolio", "Watchlist", "News Intelligence",
       "AI Agents", "Automation & Schedule", "Reports & Presentations", "Settings"]
results: list[tuple[str, bool, str]] = []
console_errors: list[str] = []
bad_responses: list[str] = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""), flush=True)


def settle(page, ms=1500):
    try:
        page.wait_for_load_state("networkidle", timeout=15000)
    except Exception:
        pass
    page.wait_for_timeout(ms)


def error_boxes(page):
    return [t.strip() for t in page.locator("div.bg-red-50").all_inner_texts() if t.strip()]


def shot(page, name, full=True):
    page.screenshot(path=os.path.join(OUT, f"{name}.png"), full_page=full)


with sync_playwright() as p:
    browser = p.chromium.launch(channel="msedge", headless=True)
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.on("console", lambda m: console_errors.append(f"{page.url} :: {m.text[:200]}") if m.type == "error" else None)
    page.on("pageerror", lambda e: console_errors.append(f"{page.url} :: PAGEERROR {e}"))
    page.on("response", lambda r: bad_responses.append(f"{r.status} {r.url}") if "/api/" in r.url and r.status >= 400 else None)

    # 1. Every navigation entry, clicked from the sidebar like a user would.
    page.goto(BASE + "/")
    settle(page)
    for label in NAV:
        page.get_by_role("link", name=re.compile("^" + re.escape(label))).first.click()
        settle(page)
        h1 = page.locator("h1").first.inner_text(timeout=10000) if page.locator("h1").count() else ""
        errs = error_boxes(page)
        check(f"nav: {label}", h1 and not errs, f"url={page.url.replace(BASE, '')} h1={h1!r}" + (f" errors={errs}" if errs else ""))
        shot(page, "nav_" + re.sub(r"\W+", "_", label.lower()).strip("_"))

    # 2. Dashboard content.
    page.goto(BASE + "/")
    settle(page, 2500)
    body = page.locator("main").inner_text()
    check("dashboard: brief headline shown", "Latest intelligence brief" in body and "Why it matters" in body)
    check("dashboard: portfolio stats", "Portfolio value" in body and "Unrealised P&L" in body)

    # 3. Stock search -> analysis page with chart.
    page.goto(BASE + "/analysis")
    settle(page)
    box = page.locator("input").first
    box.fill("tata motors")
    page.wait_for_timeout(1500)
    opts = page.locator("ul button, [role=listbox] button, div.absolute button")
    check("analysis: search suggestions", opts.count() > 0, f"{opts.count()} options")
    if opts.count():
        first = opts.first.inner_text().split("\n")[0]
        opts.first.click()
        page.wait_for_url(re.compile(r"/analysis/[A-Z0-9&-]+"), timeout=20000)
        settle(page, 4000)
        canvases = page.locator("canvas").count()
        check("analysis: stock page with price chart", canvases > 0 and not error_boxes(page),
              f"{page.url.replace(BASE, '')} canvases={canvases} picked={first!r}")
        shot(page, "analysis_stock")

    # 4. Watchlist add + remove.
    page.goto(BASE + "/watchlist")
    settle(page)
    page.get_by_placeholder("Add a company to the watchlist…").fill("asian paints")
    page.wait_for_timeout(1500)
    page.locator("div.absolute button, ul button").first.click()
    try:
        page.get_by_role("link", name="ASIANPAINT", exact=True).wait_for(timeout=20000)
        added = True
    except Exception:
        added = False
    check("watchlist: add Asian Paints", added)
    shot(page, "watchlist_added")
    if added:
        page.get_by_label("Remove ASIANPAINT").click()
        page.wait_for_timeout(2500)
        check("watchlist: remove Asian Paints", page.get_by_role("link", name="ASIANPAINT", exact=True).count() == 0)

    # 5. News tabs.
    page.goto(BASE + "/news")
    settle(page)
    for tab in ["Exchange filings", "Alerts", "Events"]:
        page.get_by_role("button", name=tab, exact=True).click()
        settle(page, 1000)
        rows = page.locator("main li, main tr, main article").count()
        check(f"news: tab {tab}", not error_boxes(page) and rows > 0, f"{rows} rows")

    # 6. Reports: open the newest, check sections and downloads.
    page.goto(BASE + "/reports")
    settle(page)
    links = page.locator("a[href^='/reports/']")
    check("reports: list", links.count() > 0, f"{links.count()} reports")
    if links.count():
        title = links.first.inner_text()
        links.first.click()
        page.wait_for_url(re.compile(r"/reports/\d+"), timeout=15000)
        settle(page, 3000)
        h2 = page.locator("main h2").count()
        imgs = page.locator("main img").count()
        check("report viewer: sections and charts", h2 >= 5 and imgs > 0, f"{title!r} h2={h2} charts={imgs}")
        shot(page, "report_viewer")
        for a in page.locator("a[href*='/download/']").all():
            href = a.get_attribute("href")
            r = ctx.request.get(BASE + href)
            check(f"report download {href.rsplit('/', 1)[-1]}", r.ok and len(r.body()) > 10000,
                  f"{r.status} {len(r.body()) // 1024} KB {r.headers.get('content-type', '')}")

    # 7. Research planner (LLM): plan only, do not launch a run.
    page.goto(BASE + "/research")
    settle(page)
    page.locator("textarea").first.fill("Deep dive on Tata Motors for 5 years with technicals, debt and competitor benchmarking")
    t0 = time.time()
    page.get_by_role("button", name="Plan with AI").click()
    try:
        page.get_by_label(re.compile(r"^Remove TMPV|^Remove TATAMOTORS|^Remove TMCV")).first.wait_for(timeout=180000)
        planned = True
    except Exception:
        planned = False
    check("research: AI planner filled the spec", planned and not error_boxes(page),
          f"{time.time() - t0:.0f}s" + (f" errors={error_boxes(page)}" if error_boxes(page) else ""))
    shot(page, "research_planned")

    # 8. Settings: LLM connection test.
    page.goto(BASE + "/settings")
    settle(page)
    page.get_by_role("button", name="Test connection").click()
    # Up to 2 minutes: Ollama may first have to load gpt-oss:20b if another client swapped models.
    spin = page.get_by_role("button", name="Test connection").locator("svg.animate-spin")
    try:
        spin.wait_for(state="attached", timeout=5000)  # the request has started...
    except Exception:
        pass  # ...or it already finished
    spin.wait_for(state="detached", timeout=120000)
    page.wait_for_timeout(500)
    txt = page.locator("main").inner_text()
    m = re.search(r"(Connected[^\n]*|OK[^\n]*|ms[^\n]*)", txt)
    check("settings: LLM test connection", not error_boxes(page) and m, m.group(0)[:120] if m else "no result text")
    shot(page, "settings_llm_test", full=False)

    # 9. Phone viewport: drawer menu works and pages do not overflow sideways.
    mob = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2).new_page()
    mob.on("pageerror", lambda e: console_errors.append(f"{mob.url} :: PAGEERROR {e}"))
    mob.goto(BASE + "/")
    settle(mob, 2500)
    shot(mob, "mobile_dashboard")
    mob.get_by_label("Open menu").click()
    mob.wait_for_timeout(600)
    shot(mob, "mobile_menu_open", full=False)
    mob.get_by_role("link", name=re.compile("^Portfolio")).click()
    mob.wait_for_url(re.compile(r"/portfolio$"), timeout=15000)
    mob.wait_for_timeout(800)
    drawer_closed = mob.evaluate("document.querySelector('aside').getBoundingClientRect().right <= 0")
    check("mobile: menu navigates and closes", drawer_closed)
    for path in ["/", "/portfolio", "/news", "/analysis/RELIANCE", "/research"]:
        mob.goto(BASE + path)
        settle(mob, 2500)
        overflow = mob.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        check(f"mobile: no horizontal overflow {path}", overflow <= 2, f"overflow={overflow}px")
        shot(mob, "mobile_" + (re.sub(r"\W+", "_", path).strip("_") or "home"))

    browser.close()

print("\nconsole errors:", len(console_errors))
for e in console_errors[:20]:
    print("  ", e)
print("API responses >= 400:", len(bad_responses))
for b in bad_responses[:20]:
    print("  ", b)
failed = [r for r in results if not r[1]]
print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
sys.exit(1 if failed else 0)
