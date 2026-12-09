"""06 — Daily Intelligence Report page for RETAILPULSE AI."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from core.database import (
    get_daily_report,
    list_daily_reports,
    list_report_approval_history,
    update_report_approval,
)
from core.formatting import format_currency
from core.models import AnalyticsBundle, StructuredAIBrief
from modules.state_helpers import get_active_theme, run_full_workflow_in_session
from modules.styles import (
    render_kpi_strip,
    render_masthead,
    render_section_header,
    render_table,
)
from reports.excel_generator import (
    export_daily_brief_csv_bytes,
    export_daily_brief_excel_bytes,
)
from reports.html_generator import render_daily_brief_html
from reports.pdf_generator import generate_daily_brief_pdf


def render_daily_brief() -> None:
    theme = get_active_theme()
    bundle: AnalyticsBundle | None = st.session_state.get("analytics_bundle")
    brief: StructuredAIBrief | None = st.session_state.get("ai_brief")
    latest_report_id: str | None = st.session_state.get("latest_report_id")
    vals = st.session_state.get("validations", {})

    render_masthead(
        kicker="06 / EXECUTIVE BRIEFING PUBLICATION",
        title="DAILY INTELLIGENCE",
        meta_items=[
            f"REPORT ID: {latest_report_id or 'UNSAVED'}",
            f"REPORT DATE: {bundle.reporting_date if bundle else 'N/A'}",
            f"CURRENCY: {bundle.currency if bundle else 'INR'}",
            f"AI MODE: {brief.mode.upper() if brief else 'NOT GENERATED'}",
        ],
    )

    history = list_daily_reports(limit=25)
    c_gen, c_sel, c_load = st.columns([1.2, 2.0, 1.0], vertical_alignment="bottom")
    with c_gen:
        if st.button("GENERATE & SAVE BRIEF", type="primary", width="stretch", key="db_gen_btn"):
            with st.spinner("Running validation, Python KPI engine, and AI narrative generator..."):
                run_full_workflow_in_session(trigger_type="manual")
            st.rerun()

    selected_label = None
    options = {}
    with c_sel:
        if history:
            options = {
                f"{r['report_id']} | {r['reporting_date']} | {r.get('currency', 'INR')} | {r['ai_mode']} | {r['approval_status']}": r["report_id"]
                for r in history
            }
            selected_label = st.selectbox("OPEN HISTORICAL REPORT", options=list(options.keys()))
    with c_load:
        if history and selected_label:
            if st.button("LOAD SELECTED", width="stretch", key="db_load_hist"):
                rec = get_daily_report(options[selected_label])
                if rec:
                    st.session_state["analytics_bundle"] = AnalyticsBundle(**rec["analytics"])
                    st.session_state["ai_brief"] = StructuredAIBrief(**rec["ai_brief"])
                    st.session_state["latest_report_id"] = rec["report_id"]
                    st.rerun()

    if not bundle or not brief:
        st.info("Click 'GENERATE & SAVE BRIEF' above to produce the management report.")
        return

    cur = bundle.currency
    st.markdown(
        f"<div class='rp-notice'><strong>VERIFICATION BOUNDARY:</strong> "
        f"Numerical metrics are calculated deterministically by Python ({cur}). Narrative sections below are produced in "
        f"<strong>{brief.mode.upper()}</strong> ({brief.model_used}). "
        f"{'SYNTHETIC DEMONSTRATION DATA ACTIVE. ' if brief.is_synthetic_demo else ''}"
        f"Quality Score: <strong>{bundle.data_quality_score}/100 ({bundle.reliability_status})</strong></div>",
        unsafe_allow_html=True,
    )

    s = bundle.sales
    render_kpi_strip([
        ("VERIFIED NET REVENUE", format_currency(s.total_revenue, cur) if s.available else "N/A", "Python-calculated"),
        ("REVENUE GROWTH", f"{s.revenue_growth_pct:+.2f}%" if s.available and s.revenue_growth_pct is not None else "N/A", "Valid period comparison"),
        ("INVENTORY ALERTS", f"{(bundle.inventory.out_of_stock_count or 0) + (bundle.inventory.low_stock_count or 0)}" if bundle.inventory.available else "N/A", "OOS + Low stock SKUs"),
        ("ATTENDANCE / RATING", f"{bundle.workforce.attendance_percentage or 'N/A'}% / {bundle.feedback.average_rating or 'N/A'}", "Staffing / Customer score"),
    ])

    render_section_header("A. EXECUTIVE SUMMARY")
    st.markdown(f'<div class="rp-editorial">{brief.executive_summary}</div>', unsafe_allow_html=True)

    render_section_header("B. SALES PERFORMANCE")
    st.write(brief.sales_performance)

    render_section_header("C. INVENTORY INTELLIGENCE")
    st.write(brief.inventory_alerts)

    render_section_header("D. WORKFORCE PERFORMANCE")
    st.write(brief.workforce_overview)

    render_section_header("E. CUSTOMER EXPERIENCE")
    st.write(brief.customer_feedback)

    render_section_header("F. OPERATIONAL RISKS & STRUCTURED INSIGHTS")
    if brief.operational_risks:
        render_table(pd.DataFrame([r.model_dump() for r in brief.operational_risks]))
    if brief.insights:
        with st.expander("STRUCTURED ANALYTICAL FINDINGS (FINDING · EVIDENCE · IMPACT · ACTION · CONFIDENCE)", expanded=True):
            render_table(pd.DataFrame([i.model_dump() for i in brief.insights]))
    if brief.key_changes:
        for item in brief.key_changes:
            st.markdown(f"- {item}")

    render_section_header("G. RECOMMENDED MANAGEMENT ACTIONS")
    if brief.priority_actions:
        render_table(pd.DataFrame([a.model_dump() for a in brief.priority_actions]))
    else:
        st.info("No urgent management actions generated.")

    render_section_header("H. DATA RELIABILITY STATEMENT & SOURCE TIMESTAMPS")
    st.write(brief.data_reliability_statement or brief.data_quality)
    ts_rows = [
        {
            "Source": k.upper(),
            "Classification": m.reliability_classification.value,
            "Completeness": f"{m.completeness_pct}%",
            "Quality Score": f"{m.data_quality_score}/100",
            "Accepted / Total": f"{m.accepted_count} / {m.record_count}",
            "Rejected": m.rejected_count,
            "Source Timestamp": m.source_timestamp or "N/A",
        }
        for k, m in bundle.sources.items()
    ]
    render_table(pd.DataFrame(ts_rows))

    render_section_header("EXPORT SNAPSHOT (PDF · 8-SHEET EXCEL · CSV · HTML)")
    pdf_path = generate_daily_brief_pdf(bundle, brief, report_id=latest_report_id)
    pdf_bytes = Path(pdf_path).read_bytes()
    xlsx_bytes = export_daily_brief_excel_bytes(bundle, brief, validations=vals, report_id=latest_report_id)
    csv_bytes = export_daily_brief_csv_bytes(bundle)
    html_download = render_daily_brief_html(bundle, brief, report_id=latest_report_id, theme="light")
    html_preview = render_daily_brief_html(bundle, brief, report_id=latest_report_id, theme=theme)

    e1, e2, e3, e4 = st.columns(4, vertical_alignment="bottom")
    e1.download_button("DOWNLOAD PDF (4-PAGE)", data=pdf_bytes, file_name=f"retailpulse_brief_{bundle.reporting_date}.pdf", mime="application/pdf", width="stretch")
    e2.download_button("DOWNLOAD EXCEL (8-SHEET)", data=xlsx_bytes, file_name=f"retailpulse_brief_{bundle.reporting_date}.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", width="stretch")
    e3.download_button("DOWNLOAD CSV", data=csv_bytes, file_name=f"retailpulse_kpis_{bundle.reporting_date}.csv", mime="text/csv", width="stretch")
    e4.download_button("DOWNLOAD HTML", data=html_download.encode("utf-8"), file_name=f"retailpulse_brief_{bundle.reporting_date}.html", mime="text/html", width="stretch")

    with st.expander("PREVIEW PRINT-FRIENDLY HTML BRIEF"):
        st.components.v1.html(html_preview, height=580, scrolling=True)

    if latest_report_id:
        render_section_header("APPROVAL LIFECYCLE (DRAFT → PENDING → APPROVED → DELIVERED)")
        rec = get_daily_report(latest_report_id)
        cur_status = rec.get("approval_status", "PENDING_APPROVAL") if rec else "PENDING_APPROVAL"
        st.markdown(f"**CURRENT LIFECYCLE STATUS:** `{cur_status}`")

        a1, a2, a3, a4 = st.columns([1.4, 1.4, 1.0, 1.0], vertical_alignment="bottom")
        approver = a1.text_input("Manager Name / Initials", value="Store Manager", key="approver_name")
        comment = a2.text_input("Approval / Rejection Note", value="", key="approver_comment")
        if a3.button("APPROVE REPORT", type="primary", width="stretch", key="db_approve_btn"):
            update_report_approval(latest_report_id, "APPROVED", approver or "Store Manager", comment)
            st.success(f"Report {latest_report_id} APPROVED for SMTP delivery.")
            st.rerun()
        if a4.button("REJECT & REGENERATE", width="stretch", key="db_reject_btn"):
            update_report_approval(latest_report_id, "REJECTED", approver or "Store Manager", comment or "Rejected for regeneration")
            with st.spinner("Regenerating fresh daily brief..."):
                run_full_workflow_in_session(trigger_type="manual")
            st.rerun()

        appr_hist = list_report_approval_history(latest_report_id)
        if appr_hist:
            with st.expander("APPROVAL AUDIT TRAIL"):
                render_table(pd.DataFrame(appr_hist))
