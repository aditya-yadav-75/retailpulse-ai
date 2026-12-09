"""HTML editorial report generator for RETAILPULSE AI."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional

from jinja2 import Environment, FileSystemLoader, select_autoescape

from config.settings import REPORTS_GENERATED_DIR, TEMPLATES_DIR
from core.formatting import format_currency
from core.models import AnalyticsBundle, StructuredAIBrief


def render_daily_brief_html(
    bundle: AnalyticsBundle,
    brief: StructuredAIBrief,
    generated_at: Optional[str] = None,
    report_id: Optional[str] = None,
    theme: str = "light",
) -> str:
    """Render the Daily Intelligence Brief HTML using Jinja2."""
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    template = env.get_template("daily_brief.html")
    gen_time = generated_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return template.render(
        bundle=bundle,
        brief=brief,
        generated_at=gen_time,
        report_id=report_id,
        theme=theme,
        fmt_curr=format_currency,
    )


def save_daily_brief_html(
    bundle: AnalyticsBundle,
    brief: StructuredAIBrief,
    output_path: Optional[Path] = None,
    report_id: Optional[str] = None,
) -> Path:
    """Render and write the Daily Intelligence Brief HTML file."""
    out = output_path or (
        REPORTS_GENERATED_DIR / f"retailpulse_brief_{bundle.reporting_date}.html"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    html_str = render_daily_brief_html(bundle, brief, report_id=report_id)
    out.write_text(html_str, encoding="utf-8")
    return out
