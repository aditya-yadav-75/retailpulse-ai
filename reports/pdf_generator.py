"""4-Page Print-Ready Editorial PDF Generator using ReportLab for RETAILPULSE AI.

Registers system Unicode TTF fonts supporting the INR Rupee glyph (₹) when
available, falls back cleanly to ASCII 'INR ' if absent, and embeds crisp vector
bar charts directly into the PDF alongside Sections A–H.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple

from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    HRFlowable,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from config.settings import REPORTS_GENERATED_DIR
from core.formatting import format_currency
from core.models import AnalyticsBundle, StructuredAIBrief
from core.security import escape_xml_for_pdf

INK = colors.HexColor("#111111")
MUTED = colors.HexColor("#686868")
RULE = colors.HexColor("#222222")
ACCENT = colors.HexColor("#B5121B")
GRID_LIGHT = colors.HexColor("#C8C4BA")
BG_SURFACE = colors.HexColor("#F3F1EB")


def _register_fonts() -> Tuple[str, str, str, str, bool]:
    """Register Unicode TTF fonts supporting U+20B9 (₹) if present on host OS."""
    sans_candidates = [
        "/System/Library/Fonts/SFNS.ttf",
        "/System/Library/Fonts/Supplemental/Georgia.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    bold_candidates = [
        "/System/Library/Fonts/Supplemental/Georgia Bold.ttf",
        "/System/Library/Fonts/SFNS.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]
    mono_candidates = [
        "/System/Library/Fonts/SFNSMono.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    ]

    def _try_reg(name: str, paths: List[str]) -> Optional[str]:
        for p in paths:
            if Path(p).exists():
                try:
                    f = TTFont(name, p)
                    if 0x20B9 in f.face.charWidths:
                        pdfmetrics.registerFont(f)
                        return name
                except Exception:
                    continue
        return None

    sans = _try_reg("RP_Sans", sans_candidates)
    bold = _try_reg("RP_Bold", bold_candidates)
    mono = _try_reg("RP_Mono", mono_candidates)
    if sans and mono:
        return sans, bold or sans, mono, mono, True
    return "Helvetica", "Helvetica-Bold", "Courier", "Courier-Bold", False


def _fmt_pdf_curr(amount: Optional[float], currency: str, has_rupee_glyph: bool) -> str:
    txt = format_currency(amount, currency)
    if not has_rupee_glyph and "₹" in txt:
        txt = txt.replace("₹", "INR ")
    return txt


def _styles(sans: str, bold: str, mono: str, mono_bold: str):
    base = getSampleStyleSheet()
    return {
        "brand": ParagraphStyle("brand", parent=base["Normal"], fontName=bold, fontSize=9, leading=12, textColor=INK),
        "title": ParagraphStyle("title", parent=base["Normal"], fontName=bold, fontSize=21, leading=25, textColor=INK),
        "tag": ParagraphStyle("tag", parent=base["Normal"], fontName=mono_bold, fontSize=9, leading=12, textColor=ACCENT, spaceBefore=7, spaceAfter=4),
        "meta": ParagraphStyle("meta", parent=base["Normal"], fontName=mono, fontSize=8, leading=11.5, textColor=MUTED),
        "body": ParagraphStyle("body", parent=base["Normal"], fontName=sans, fontSize=9.2, leading=13.5, textColor=INK),
        "lead": ParagraphStyle("lead", parent=base["Normal"], fontName=sans, fontSize=10.5, leading=15, textColor=INK),
        "small": ParagraphStyle("small", parent=base["Normal"], fontName=sans, fontSize=8, leading=11, textColor=MUTED),
        "kpi_lbl": ParagraphStyle("kpi_lbl", parent=base["Normal"], fontName=mono, fontSize=7.2, leading=10, textColor=MUTED),
        "kpi_val": ParagraphStyle("kpi_val", parent=base["Normal"], fontName=mono_bold, fontSize=13, leading=16, textColor=INK),
    }


def _styled_table(data: List[List[str]], mono_bold: str, sans: str, col_widths: Optional[List[float]] = None) -> Table:
    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, 0), mono_bold),
                ("FONTSIZE", (0, 0), (-1, 0), 7.8),
                ("TEXTCOLOR", (0, 0), (-1, 0), MUTED),
                ("LINEBELOW", (0, 0), (-1, 0), 1.2, RULE),
                ("FONTNAME", (0, 1), (-1, -1), sans),
                ("FONTSIZE", (0, 1), (-1, -1), 8.0),
                ("TEXTCOLOR", (0, 1), (-1, -1), INK),
                ("LINEBELOW", (0, 1), (-1, -1), 0.5, GRID_LIGHT),
                ("TOPPADDING", (0, 0), (-1, -1), 4.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    return tbl


def _build_revenue_bar_drawing(trend: List[dict], width: float, mono: str, currency: str) -> Drawing:
    drawing = Drawing(width, 130)
    drawing.add(String(0, 118, f"DAILY NET REVENUE TREND ({currency})", fontName=mono, fontSize=8, fillColor=MUTED))
    chart = VerticalBarChart()
    chart.x = 38
    chart.y = 20
    chart.width = width - 52
    chart.height = 86
    chart.data = [[float(d["revenue"]) for d in trend]]
    chart.categoryAxis.categoryNames = [d["date"][5:] for d in trend]
    chart.categoryAxis.labels.fontName = mono
    chart.categoryAxis.labels.fontSize = 7
    chart.valueAxis.labels.fontName = mono
    chart.valueAxis.labels.fontSize = 7
    chart.valueAxis.valueMin = 0
    chart.bars[0].fillColor = INK
    chart.bars[0].strokeColor = INK
    drawing.add(chart)
    return drawing


def _add_footer(canvas, doc, mono: str):
    canvas.saveState()
    canvas.setStrokeColor(RULE)
    canvas.setLineWidth(0.75)
    canvas.line(18 * mm, 14 * mm, A4[0] - 18 * mm, 14 * mm)
    canvas.setFont(mono, 7.5)
    canvas.setFillColor(MUTED)
    canvas.drawString(18 * mm, 9.5 * mm, "RETAILPULSE AI | Case Study 175 | ITM Skills University")
    canvas.drawRightString(A4[0] - 18 * mm, 9.5 * mm, f"Page {doc.page} of 4")
    canvas.restoreState()


def generate_daily_brief_pdf(
    bundle: AnalyticsBundle,
    brief: StructuredAIBrief,
    output_path: Optional[Path] = None,
    report_id: Optional[str] = None,
) -> Path:
    """Create the 4-page editorial PDF report and return its output Path."""
    out = output_path or (
        REPORTS_GENERATED_DIR / f"retailpulse_brief_{bundle.reporting_date}.pdf"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    sans, bold, mono, mono_bold, has_rupee = _register_fonts()
    st = _styles(sans, bold, mono, mono_bold)
    gen_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    usable_w = A4[0] - 36 * mm
    cur = bundle.currency

    doc = SimpleDocTemplate(
        str(out),
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=20 * mm,
        title=f"RETAILPULSE Daily Brief — {bundle.reporting_date}",
    )

    story = []

    # ---------------- PAGE 1 ----------------
    story.append(Paragraph("RETAILPULSE // OPERATIONS INTELLIGENCE", st["brand"]))
    story.append(Paragraph("DAILY INTELLIGENCE BRIEF", st["title"]))
    story.append(
        Paragraph(
            f"REPORT ID: {report_id or 'SNAPSHOT'} | DATE: {bundle.reporting_date} | CURRENCY: {cur} | "
            f"PERIOD: {bundle.reporting_period} | GENERATED: {gen_time} | MODE: {brief.mode.upper()}",
            st["meta"],
        )
    )
    if bundle.is_synthetic_demo:
        story.append(Spacer(1, 2 * mm))
        story.append(
            Paragraph(
                f"NOTICE: SYNTHETIC DEMONSTRATION DATA ({cur}) ACTIVE — FOR CASE STUDY 175 EVALUATION.",
                st["tag"],
            )
        )
    story.append(Spacer(1, 3 * mm))
    story.append(HRFlowable(width="100%", thickness=1.5, color=RULE))
    story.append(Spacer(1, 3 * mm))

    rev_str = _fmt_pdf_curr(bundle.sales.total_revenue, cur, has_rupee) if bundle.sales.available else "N/A"
    chg_str = f"{bundle.sales.revenue_growth_pct:+.2f}%" if bundle.sales.available and bundle.sales.revenue_growth_pct is not None else "N/A"
    unit_tx_str = f"{bundle.sales.total_units_sold} / {bundle.sales.total_transactions}" if bundle.sales.available else "N/A"
    att_rat_str = f"{bundle.workforce.attendance_percentage or 'N/A'}% / {bundle.feedback.average_rating or 'N/A'}"

    kpi_table = Table(
        [
            [
                Paragraph("NET REVENUE", st["kpi_lbl"]),
                Paragraph("REVENUE GROWTH", st["kpi_lbl"]),
                Paragraph("UNITS / ORDERS", st["kpi_lbl"]),
                Paragraph("ATTENDANCE / RATING", st["kpi_lbl"]),
            ],
            [
                Paragraph(rev_str, st["kpi_val"]),
                Paragraph(chg_str, st["kpi_val"]),
                Paragraph(unit_tx_str, st["kpi_val"]),
                Paragraph(att_rat_str, st["kpi_val"]),
            ],
        ],
        colWidths=[usable_w / 4.0] * 4,
    )
    kpi_table.setStyle(
        TableStyle(
            [
                ("LINEABOVE", (0, 0), (-1, 0), 1.2, RULE),
                ("LINEBELOW", (0, -1), (-1, -1), 1.2, RULE),
                ("LINEAFTER", (0, 0), (2, -1), 0.75, RULE),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(kpi_table)
    story.append(Spacer(1, 4 * mm))

    story.append(Paragraph("A. EXECUTIVE SUMMARY", st["tag"]))
    story.append(Paragraph(escape_xml_for_pdf(brief.executive_summary), st["lead"]))
    story.append(Spacer(1, 3 * mm))

    story.append(Paragraph("CRITICAL EXCEPTIONS & OPERATIONAL RISKS", st["tag"]))
    if bundle.exceptions:
        exc_rows = [["SEVERITY", "DOMAIN", "EXCEPTION", "DETAIL"]]
        for exc in bundle.exceptions:
            detail_clean = exc.detail.replace("₹", "INR " if not has_rupee else "₹")
            exc_rows.append([
                escape_xml_for_pdf(exc.severity),
                escape_xml_for_pdf(exc.domain),
                Paragraph(escape_xml_for_pdf(exc.title), st["small"]),
                Paragraph(escape_xml_for_pdf(detail_clean), st["small"]),
            ])
        story.append(_styled_table(exc_rows, mono_bold, sans, [22 * mm, 28 * mm, 44 * mm, usable_w - 94 * mm]))
    else:
        story.append(Paragraph("No critical operational exceptions detected for this reporting date.", st["body"]))

    story.append(PageBreak())

    # ---------------- PAGE 2 ----------------
    story.append(Paragraph("B. SALES PERFORMANCE & REVENUE TRENDS", st["tag"]))
    story.append(Paragraph(escape_xml_for_pdf(brief.sales_performance.replace("₹", "INR " if not has_rupee else "₹")), st["body"]))
    story.append(Spacer(1, 3 * mm))

    if bundle.sales.daily_revenue_trend:
        story.append(_build_revenue_bar_drawing(bundle.sales.daily_revenue_trend, usable_w, mono, cur))
        story.append(Spacer(1, 3 * mm))

    if bundle.sales.best_selling_products:
        story.append(Paragraph("TOP PRODUCT PERFORMANCE", st["tag"]))
        prod_rows = [["SKU", "PRODUCT", "CATEGORY", "UNITS", "REVENUE"]]
        for p in bundle.sales.best_selling_products[:5]:
            prod_rows.append([
                escape_xml_for_pdf(p["product_id"]),
                Paragraph(escape_xml_for_pdf(p["product_name"]), st["small"]),
                escape_xml_for_pdf(p["category"]),
                str(p["units"]),
                _fmt_pdf_curr(p["revenue"], cur, has_rupee),
            ])
        story.append(_styled_table(prod_rows, mono_bold, sans, [22 * mm, 64 * mm, 32 * mm, 18 * mm, usable_w - 136 * mm]))
        story.append(Spacer(1, 4 * mm))

    story.append(Paragraph("C. INVENTORY INTELLIGENCE & REPLENISHMENT", st["tag"]))
    story.append(Paragraph(escape_xml_for_pdf(brief.inventory_alerts.replace("₹", "INR " if not has_rupee else "₹")), st["body"]))
    story.append(Spacer(1, 3 * mm))
    if bundle.inventory.replenishment_requirements:
        inv_rows = [["SKU", "PRODUCT", "STOCK", "REORDER", "DAYS LEFT", "URGENCY"]]
        for p in bundle.inventory.replenishment_requirements[:10]:
            days_txt = str(p["days_remaining"]) if p.get("days_remaining") is not None else "N/A"
            inv_rows.append([
                escape_xml_for_pdf(p["product_id"]),
                Paragraph(escape_xml_for_pdf(p["product_name"]), st["small"]),
                str(p["available_stock"]),
                str(p["reorder_level"]),
                days_txt,
                escape_xml_for_pdf(p.get("urgency", "LOW")),
            ])
        story.append(_styled_table(inv_rows, mono_bold, sans, [22 * mm, 64 * mm, 18 * mm, 20 * mm, 20 * mm, usable_w - 144 * mm]))

    story.append(PageBreak())

    # ---------------- PAGE 3 ----------------
    story.append(Paragraph("D. WORKFORCE PERFORMANCE", st["tag"]))
    story.append(Paragraph(escape_xml_for_pdf(brief.workforce_overview), st["body"]))
    story.append(Spacer(1, 3 * mm))
    if bundle.workforce.attendance_by_shift:
        wf_rows = [["SHIFT", "SCHEDULED", "PRESENT", "ABSENT", "UNKNOWN", "ATTENDANCE"]]
        for s in bundle.workforce.attendance_by_shift:
            wf_rows.append([
                escape_xml_for_pdf(s["shift"]),
                str(s["scheduled"]),
                str(s["present"]),
                str(s["absent"]),
                str(s["unknown"]),
                f"{s['attendance_pct']}%" if s["attendance_pct"] is not None else "N/A",
            ])
        story.append(_styled_table(wf_rows, mono_bold, sans, [32 * mm, 26 * mm, 24 * mm, 24 * mm, 24 * mm, usable_w - 130 * mm]))
        story.append(Spacer(1, 4 * mm))

    story.append(Paragraph("E. CUSTOMER EXPERIENCE & SENTIMENT", st["tag"]))
    story.append(Paragraph(f"Method: {escape_xml_for_pdf(bundle.feedback.sentiment_method)}", st["meta"]))
    story.append(Paragraph(escape_xml_for_pdf(brief.customer_feedback), st["body"]))
    story.append(Spacer(1, 3 * mm))
    if bundle.feedback.common_complaint_themes:
        fb_rows = [["COMPLAINT THEME", "COUNT", "TRACEABLE FEEDBACK IDS"]]
        for t in bundle.feedback.common_complaint_themes:
            fb_rows.append([escape_xml_for_pdf(t["theme"]), str(t["count"]), Paragraph(escape_xml_for_pdf(", ".join(t["feedback_ids"])), st["small"])])
        story.append(_styled_table(fb_rows, mono_bold, sans, [45 * mm, 20 * mm, usable_w - 65 * mm]))
        story.append(Spacer(1, 4 * mm))

    story.append(Paragraph("G. RECOMMENDED MANAGEMENT ACTIONS", st["tag"]))
    if brief.priority_actions:
        act_rows = [["#", "DOMAIN", "ACTION", "EVIDENCE & LIMITATION"]]
        for a in brief.priority_actions:
            act_rows.append([
                str(a.priority),
                escape_xml_for_pdf(a.domain),
                Paragraph(escape_xml_for_pdf(a.action), st["small"]),
                Paragraph(f"Evidence: {escape_xml_for_pdf(a.evidence)}<br/>Limitation: {escape_xml_for_pdf(a.limitation)}", st["small"]),
            ])
        story.append(_styled_table(act_rows, mono_bold, sans, [10 * mm, 28 * mm, 62 * mm, usable_w - 100 * mm]))

    story.append(PageBreak())

    # ---------------- PAGE 4 ----------------
    story.append(Paragraph("H. DATA RELIABILITY STATEMENT & TIMESTAMPS", st["tag"]))
    story.append(Paragraph(escape_xml_for_pdf((brief.data_reliability_statement or brief.data_quality).replace("₹", "INR " if not has_rupee else "₹")), st["body"]))
    story.append(Spacer(1, 4 * mm))

    dq_rows = [["FEED", "CLASSIFICATION", "COMPLETENESS", "SCORE", "ACCEPTED/TOTAL", "SOURCE TIMESTAMP"]]
    for name, meta in bundle.sources.items():
        dq_rows.append([
            name.upper(),
            meta.reliability_classification.value,
            f"{meta.completeness_pct}%",
            f"{meta.data_quality_score}",
            f"{meta.accepted_count}/{meta.record_count}",
            escape_xml_for_pdf(meta.source_timestamp or "N/A"),
        ])
    story.append(_styled_table(dq_rows, mono_bold, sans, [20 * mm, 30 * mm, 24 * mm, 16 * mm, 26 * mm, usable_w - 116 * mm]))
    story.append(Spacer(1, 4 * mm))

    story.append(Paragraph("DEGRADATION REASONS & CORRECTIVE ACTIONS", st["tag"]))
    if bundle.degradation_reasons:
        for reason in bundle.degradation_reasons:
            story.append(Paragraph(f"- {escape_xml_for_pdf(reason)}", st["body"]))
    else:
        story.append(Paragraph("All four operational feeds are COMPLETE with 100% data quality.", st["body"]))
    story.append(Spacer(1, 3 * mm))

    if bundle.recommended_corrective_actions:
        for act in bundle.recommended_corrective_actions:
            story.append(Paragraph(f"Action: {escape_xml_for_pdf(act)}", st["small"]))

    story.append(Spacer(1, 4 * mm))
    story.append(Paragraph("KEY OBSERVATIONS & LIMITATIONS", st["tag"]))
    for obs in brief.key_changes:
        story.append(Paragraph(f"- {escape_xml_for_pdf(obs.replace('₹', 'INR ' if not has_rupee else '₹'))}", st["body"]))
    story.append(Spacer(1, 3 * mm))
    story.append(Paragraph(escape_xml_for_pdf(brief.interpretations_vs_facts_note), st["meta"]))

    doc.build(
        story,
        onFirstPage=lambda c, d: _add_footer(c, d, mono),
        onLaterPages=lambda c, d: _add_footer(c, d, mono),
    )
    return out
