"""Build docs/AI-Stock-Intelligence-User-Guide.pdf from guide.html (needs playwright and Microsoft Edge)."""
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "AI-Stock-Intelligence-User-Guide.pdf"
FOOT = ('<div style="width:100%;font:8px Segoe UI,Arial;color:#5b6674;padding:0 17mm;display:flex;justify-content:space-between">'
        '<span>AI Stock Intelligence: User Guide</span><span>Page <span class="pageNumber"></span> of <span class="totalPages"></span></span></div>')

with sync_playwright() as p:
    b = p.chromium.launch(channel="msedge")
    page = b.new_page()
    page.goto((HERE / "guide.html").as_uri(), wait_until="networkidle")
    page.pdf(path=str(OUT), prefer_css_page_size=True, print_background=True, display_header_footer=True,
             header_template="<span></span>", footer_template=FOOT, tagged=True, outline=True)
    b.close()
print(OUT, OUT.stat().st_size // 1024, "KB")
