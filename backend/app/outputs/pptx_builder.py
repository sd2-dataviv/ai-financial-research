"""Management-ready deck: one slide per section (key points + chart) plus slides for key tables."""
from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.util import Emu, Inches, Pt

from app.config import DISCLAIMER, get_settings
from app.db.models import Report

INK = RGBColor(0x19, 0x19, 0x19)
INK2 = RGBColor(0x66, 0x66, 0x66)
ACCENT = RGBColor(0x25, 0x7D, 0xE0)
RULE = RGBColor(0xE7, 0xE7, 0xE7)
HEAD_FILL = RGBColor(0xF4, 0xF8, 0xFD)

W, H = Inches(13.333), Inches(7.5)
KEY_TABLES = {"key_metrics", "annual_financials", "peers", "valuation", "scenario", "sector_summary", "constituents",
              "positions", "portfolio_summary", "growth", "technical_snapshot", "news"}
TYPE_LABELS = {"company": "Company Deep Dive", "sector": "Sector Research", "comparison": "Competitor Comparison",
               "portfolio": "Portfolio Research"}


def _text(slide, x, y, w, h, text, size=14, bold=False, color=INK, align=PP_ALIGN.LEFT):
    tb = slide.shapes.add_textbox(x, y, w, h)
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = text
    p.alignment = align
    for r in p.runs:
        r.font.size, r.font.bold, r.font.color.rgb = Pt(size), bold, color
    return tb


def _frame(prs, title: str, kicker: str | None = None, page: int | None = None):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    bar = s.shapes.add_shape(1, Inches(0.5), Inches(0.45), Inches(0.08), Inches(0.62))
    bar.fill.solid()
    bar.fill.fore_color.rgb = ACCENT
    bar.line.fill.background()
    if kicker:
        _text(s, Inches(0.72), Inches(0.3), Inches(11), Inches(0.3), kicker.upper(), 10, True, ACCENT)
    _text(s, Inches(0.72), Inches(0.52), Inches(11.8), Inches(0.7), title, 26, True)
    _text(s, Inches(0.5), Inches(7.05), Inches(10), Inches(0.3),
          "For research and information only; not investment advice.", 8, color=INK2)
    if page:
        _text(s, Inches(12.0), Inches(7.05), Inches(0.9), Inches(0.3), str(page), 8, color=INK2, align=PP_ALIGN.RIGHT)
    return s


def _bullets(slide, x, y, w, h, items: list[str], size=16):
    tb = slide.shapes.add_textbox(x, y, w, h)
    tf = tb.text_frame
    tf.word_wrap = True
    for i, it in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.text = "•  " + it
        p.space_after = Pt(10)
        for r in p.runs:
            r.font.size, r.font.color.rgb = Pt(size), INK


def _picture(slide, path: Path, x, y, max_w, max_h):
    pic = slide.shapes.add_picture(str(path), x, y)
    ratio = min(max_w / pic.width, max_h / pic.height)
    pic.width, pic.height = int(pic.width * ratio), int(pic.height * ratio)
    return pic


def _table(slide, t: dict, x, y, w, max_h):
    rows = t["rows"][:14]
    cols = t["columns"][:9]
    n_r, n_c = len(rows) + 1, len(cols)
    row_h = min(Inches(0.36), int(max_h / n_r))
    shape = slide.shapes.add_table(n_r, n_c, x, y, w, Emu(row_h * n_r))
    tbl = shape.table
    first_w = int(w * (0.34 if n_c > 3 else 0.45))
    tbl.columns[0].width = first_w
    for j in range(1, n_c):
        tbl.columns[j].width = int((w - first_w) / (n_c - 1))
    size = 11 if n_c <= 5 and n_r <= 10 else 9
    for j, c in enumerate(cols):
        cell = tbl.cell(0, j)
        cell.text = str(c)
        cell.fill.solid()
        cell.fill.fore_color.rgb = HEAD_FILL
        for p in cell.text_frame.paragraphs:
            p.alignment = PP_ALIGN.LEFT if j == 0 else PP_ALIGN.RIGHT
            for r in p.runs:
                r.font.size, r.font.bold, r.font.color.rgb = Pt(size), True, INK2
    for i, row in enumerate(rows, start=1):
        for j in range(n_c):
            cell = tbl.cell(i, j)
            cell.text = str(row[j]) if j < len(row) else ""
            cell.fill.background()
            for p in cell.text_frame.paragraphs:
                p.alignment = PP_ALIGN.LEFT if j == 0 or t["id"] == "news" else PP_ALIGN.RIGHT
                for r in p.runs:
                    r.font.size, r.font.color.rgb = Pt(size), INK
    if t.get("note"):
        _text(slide, x, y + Emu(row_h * n_r) + Inches(0.08), w, Inches(0.4), t["note"][:300], 9, color=INK2)


def build(report: Report) -> str:
    data = get_settings().data_path
    prs = Presentation()
    prs.slide_width, prs.slide_height = W, H
    page = 1

    # Title
    s = prs.slides.add_slide(prs.slide_layouts[6])
    band = s.shapes.add_shape(1, 0, 0, Inches(0.35), H)
    band.fill.solid()
    band.fill.fore_color.rgb = ACCENT
    band.line.fill.background()
    _text(s, Inches(0.9), Inches(1.6), Inches(11), Inches(0.4),
          TYPE_LABELS.get(report.research_type, "Research").upper(), 14, True, ACCENT)
    _text(s, Inches(0.9), Inches(2.1), Inches(11.5), Inches(1.8), report.title, 40, True)
    dates = " · ".join(f"{k}: {v}" for k, v in list((report.appendix or {}).get("data_dates", {}).items())[:3])
    _text(s, Inches(0.9), Inches(4.2), Inches(11.5), Inches(0.5), dates, 14, color=INK2)
    _text(s, Inches(0.9), Inches(6.2), Inches(11.5), Inches(0.9), DISCLAIMER, 9, color=INK2)

    # Agenda
    page += 1
    s = _frame(prs, "Contents", page=page)
    titles = [sec["title"] for sec in report.sections]
    half = (len(titles) + 1) // 2
    _bullets(s, Inches(0.72), Inches(1.5), Inches(5.9), Inches(5.3), titles[:half], 16)
    _bullets(s, Inches(6.9), Inches(1.5), Inches(5.9), Inches(5.3), titles[half:], 16)

    for sec in report.sections:
        page += 1
        s = _frame(prs, sec["title"], TYPE_LABELS.get(report.research_type), page)
        points = sec.get("key_points") or [p["text"][:160] for p in sec.get("paragraphs", [])[:3]]
        charts = [c for c in sec.get("charts", []) if (data / c["path"]).exists()]
        tables = [t for t in sec.get("tables", []) if t["id"] in KEY_TABLES and t["rows"]]
        if charts:
            _bullets(s, Inches(0.72), Inches(1.5), Inches(4.9), Inches(5.3), points, 15)
            _picture(s, data / charts[0]["path"], Inches(5.9), Inches(1.5), Inches(7.0), Inches(5.0))
            _text(s, Inches(5.9), Inches(6.6), Inches(7.0), Inches(0.35), charts[0]["caption"][:180], 9, color=INK2)
        elif tables and len(tables[0]["rows"]) <= 8 and len(tables[0]["columns"]) <= 4:
            _bullets(s, Inches(0.72), Inches(1.5), Inches(5.6), Inches(5.3), points, 15)
            _table(s, tables[0], Inches(6.6), Inches(1.5), Inches(6.2), Inches(4.8))
            tables = tables[1:]
        else:
            _bullets(s, Inches(0.72), Inches(1.5), Inches(11.8), Inches(5.3), points, 17)
        for c in charts[1:2]:
            page += 1
            s2 = _frame(prs, f"{sec['title']}: {c['title']}", TYPE_LABELS.get(report.research_type), page)
            _picture(s2, data / c["path"], Inches(0.72), Inches(1.45), Inches(11.9), Inches(5.2))
            _text(s2, Inches(0.72), Inches(6.65), Inches(11.9), Inches(0.35), c["caption"][:200], 9, color=INK2)
        for t in tables[:1]:
            page += 1
            s3 = _frame(prs, t["title"], sec["title"], page)
            _table(s3, t, Inches(0.72), Inches(1.45), Inches(11.9), Inches(5.0))

    # Sources
    page += 1
    s = _frame(prs, "Sources and method", page=page)
    src = [f"[{x['id']}] {x['title'][:110]}" + (f" ({x['as_of']})" if x.get("as_of") else "") for x in report.sources[:14]]
    if len(report.sources) > 14:
        src.append(f"... and {len(report.sources) - 14} more sources listed in the PDF report.")
    tb = s.shapes.add_textbox(Inches(0.72), Inches(1.45), Inches(7.4), Inches(5.4))
    tf = tb.text_frame
    tf.word_wrap = True
    for i, line in enumerate(src):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.text = line
        for r in p.runs:
            r.font.size, r.font.color.rgb = Pt(10), INK
    notes = (report.appendix or {}).get("assumptions", [])[:5]
    _bullets(s, Inches(8.4), Inches(1.45), Inches(4.5), Inches(5.4), [n[:220] for n in notes], 10)

    rel = Path("reports") / report.id / "presentation.pptx"
    out = data / rel
    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(out)
    return rel.as_posix()
