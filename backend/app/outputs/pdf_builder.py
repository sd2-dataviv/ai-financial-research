"""PDF report: Jinja2 HTML template rendered by WeasyPrint."""
from __future__ import annotations

from zoneinfo import ZoneInfo

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.config import DISCLAIMER, get_settings
from app.db.models import Report

TEMPLATES = Path(__file__).parent / "templates"
_env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(["html"]))

TYPE_LABELS = {"company": "Company Deep Dive", "sector": "Sector Research", "comparison": "Competitor Comparison",
               "portfolio": "Portfolio Research"}
BASIS_LABELS = {"verified_fact": "Verified fact", "reported_news": "Reported", "ai_interpretation": "AI interpretation",
                "model_background": "Background"}


def render_html(report: Report) -> str:
    subject = report.title.split(" - ")[0]
    return _env.get_template("report.html").render(
        r=report, subject=subject, type_label=TYPE_LABELS.get(report.research_type, "Research"),
        created=report.created_at.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%d %b %Y, %H:%M IST") if report.created_at else "",
        disclaimer=DISCLAIMER, short_disclaimer="Research and information only; not investment advice.",
        basis_labels=BASIS_LABELS,
    )


def build(report: Report) -> str:
    from weasyprint import HTML  # imported lazily: needs Pango (present in the Docker image)

    data = get_settings().data_path
    rel = Path("reports") / report.id / "report.pdf"
    out = data / rel
    out.parent.mkdir(parents=True, exist_ok=True)
    HTML(string=render_html(report), base_url=str(data) + "/").write_pdf(out)
    return rel.as_posix()
