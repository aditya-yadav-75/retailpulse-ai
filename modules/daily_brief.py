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
from core.security import escape_html
from core.storage import load_report_artifact
from modules.state_helpers import (
    check_user_permission,
    get_active_theme,
    get_current_user,
    run_full_workflow_in_session,
)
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

    can_generate = check_user_permission("generate_reports")
    can_approve = check_user_permission("approve_reports")
    can_deliver = check_user_permission("deliver_reports")
    user = get_current_user() or {"username": "Operator", "role": "Analyst"}

    history = list_daily_reports(limit=25)
    c_gen, c_sel, c_load = st.columns([1.2, 2.0, 1.0], vertical_alignment="bottom")
    with c_gen:
        if st.button("GENERATE & SAVE BRIEF", type="primary", width="stretch", key="db_gen_btn", disabled=not can_generate):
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
        f"Numerical metrics are calculated deterministically by Python ({escape_html(cur)}). Narrative sections below are produced in "
        f"<strong>{escape_html(brief.mode.upper())}</strong> ({escape_html(brief.model_used)}). "
        f"{'SYNTHETIC DEMONSTRATION DATA ACTIVE. ' if brief.is_synthetic_demo else ''}"
        f"Quality Score: <strong>{bundle.data_quality_score}/100 ({escape_html(bundle.reliability_status)})</strong></div>",
        unsafe_allow_html=True,
    )
    if brief.mode == "fallback_error" and brief.validation_errors:
        st.error(
            "GEMINI LIVE GENERATION FAILED — DETERMINISTIC FALLBACK ACTIVE: "
            + " | ".join(brief.validation_errors)
        )

    s = bundle.sales
    render_kpi_strip([
        ("VERIFIED NET REVENUE", format_currency(s.total_revenue, cur) if s.available else "N/A", "Python-calculated"),
        ("REVENUE GROWTH", f"{s.revenue_growth_pct:+.2f}%" if s.available and s.revenue_growth_pct is not None else "N/A", "Valid period comparison"),
        ("INVENTORY ALERTS", f"{(bundle.inventory.out_of_stock_count or 0) + (bundle.inventory.low_stock_count or 0)}" if bundle.inventory.available else "N/A", "OOS + Low stock SKUs"),
        ("ATTENDANCE / RATING", f"{bundle.workforce.attendance_percentage or 'N/A'}% / {bundle.feedback.average_rating or 'N/A'}", "Staffing / Customer score"),
    ])

    render_section_header("A. EXECUTIVE SUMMARY")
    st.markdown(f'<div class="rp-editorial">{escape_html(brief.executive_summary)}</div>', unsafe_allow_html=True)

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
    pdf_bytes = load_report_artifact(latest_report_id, "pdf") if latest_report_id else None
    if not pdf_bytes:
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

        if can_approve and cur_status == "PENDING_APPROVAL":
            a1, a2, a3, a4 = st.columns([1.4, 1.4, 1.0, 1.0], vertical_alignment="bottom")
            approver = a1.text_input("Manager Name / Initials", value=user.get("full_name") or user.get("username"), key="approver_name")
            comment = a2.text_input("Approval / Rejection Note", value="", key="approver_comment")
            if a3.button("APPROVE REPORT", type="primary", width="stretch", key="db_approve_btn"):
                try:
                    update_report_approval(
                        latest_report_id,
                        "APPROVED",
                        approver or user["username"],
                        comment,
                        actor_role=user["role"],
                    )
                    st.success(f"Report {latest_report_id} APPROVED for SMTP delivery.")
                    st.rerun()
                except (PermissionError, ValueError) as exc:
                    st.error(str(exc))
            if a4.button("REJECT & REGENERATE", width="stretch", key="db_reject_btn"):
                try:
                    update_report_approval(
                        latest_report_id,
                        "REJECTED",
                        approver or user["username"],
                        comment or "Rejected for regeneration",
                        actor_role=user["role"],
                    )
                    with st.spinner("Regenerating fresh daily brief..."):
                        run_full_workflow_in_session(trigger_type="manual")
                    st.rerun()
                except (PermissionError, ValueError) as exc:
                    st.error(str(exc))
        elif cur_status == "DELIVERED":
            st.info(f"Delivered to {rec.get('recipient_email')} at {rec.get('email_sent_at')}. Delivered reports are immutable.")
        elif not can_approve:
            st.info("Read-only Analyst view: Manager or Admin role is required to approve or reject reports.")

        if can_deliver and cur_status == "APPROVED":
            from config.settings import get_smtp_password
            from core.emailer import send_approved_report_email

            cfg = st.session_state["app_settings"]
            smtp_pass = get_smtp_password(st.session_state.get("smtp_password_override", ""))
            with st.expander("DELIVER APPROVED REPORT VIA SMTP"):
                d_c1, d_c2 = st.columns([2.0, 1.0], vertical_alignment="bottom")
                rec_email = d_c1.text_input("Recipient Email", value=cfg.default_recipient_email, key="db_deliver_email")
                if d_c2.button("SEND APPROVED REPORT", type="primary", width="stretch", key="db_deliver_btn"):
                    ok, msg = send_approved_report_email(
                        report_id=latest_report_id,
                        recipient_email=rec_email,
                        smtp_host=cfg.smtp_host,
                        smtp_port=cfg.smtp_port,
                        smtp_username=cfg.smtp_username,
                        smtp_password=smtp_pass,
                        use_tls=cfg.smtp_use_tls,
                        sender_email=cfg.smtp_sender_email,
                        actor_username=user["username"],
                        actor_role=user["role"],
                    )
                    if ok:
                        st.success(msg)
                        st.rerun()
                    else:
                        st.error(msg)

        appr_hist = list_report_approval_history(latest_report_id)
        if appr_hist:
            with st.expander("APPROVAL AUDIT TRAIL"):
                render_table(pd.DataFrame(appr_hist))
