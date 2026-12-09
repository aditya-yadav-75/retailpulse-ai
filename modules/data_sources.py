"""07 — Data Source Management & Reliability Audit page for RETAILPULSE AI."""

from __future__ import annotations

from datetime import date, datetime

import pandas as pd
import streamlit as st

from core.data_loader import load_uploaded_dataframe
from core.models import AnalyticsBundle
from core.scheduler import SourceInput
from core.sheets_connector import load_from_google_sheet
from modules.state_helpers import (
    check_user_permission,
    load_demo_into_session,
    recompute_analytics_only,
    reset_demo_session,
)
from modules.styles import (
    render_kpi_strip,
    render_masthead,
    render_section_header,
    render_table,
)

SOURCES_META = [
    ("sales", "01 / SALES FEED", "transaction_id, transaction_date, product_id, product_name, category, quantity, unit_price, discount, total_amount, payment_method"),
    ("inventory", "02 / INVENTORY FEED", "product_id, product_name, category, available_stock, reorder_level, maximum_stock, unit_cost, last_updated"),
    ("staffing", "03 / WORKFORCE FEED", "employee_id, employee_name, department, shift, scheduled_date, attendance_status, check_in, check_out, hours_worked"),
    ("feedback", "04 / CUSTOMER FEEDBACK FEED", "feedback_id, feedback_date, customer_rating, feedback_text, product_id, category, channel"),
]


def render_data_sources() -> None:
    cfg = st.session_state["app_settings"]
    bundle: AnalyticsBundle | None = st.session_state.get("analytics_bundle")
    vals = st.session_state.get("validations", {})

    render_masthead(
        kicker="07 / INGESTION, COMPLETENESS & SCHEMA AUDIT",
        title="DATA SOURCES",
        meta_items=[
            f"REPORTING DATE: {st.session_state['reporting_date']}",
            f"RELIABILITY: {bundle.reliability_status if bundle else 'N/A'}",
            f"QUALITY SCORE: {bundle.data_quality_score if bundle else 0}/100",
            f"STALE THRESHOLD: {cfg.stale_threshold_hours}h",
        ],
    )

    can_manage = check_user_permission("manage_data_sources")
    c_date, c_load, c_miss, c_reset = st.columns([1.2, 1.1, 1.3, 1.1], vertical_alignment="bottom")
    with c_date:
        cur_dt = date.fromisoformat(st.session_state["reporting_date"])
        new_dt = st.date_input("REPORTING DATE", value=cur_dt, key="ds_rep_date")
        if new_dt.isoformat() != st.session_state["reporting_date"]:
            st.session_state["reporting_date"] = new_dt.isoformat()
            recompute_analytics_only()
            st.rerun()
    with c_load:
        if st.button("LOAD DEMO DATA", type="primary", width="stretch", key="ds_load_demo", disabled=not can_manage):
            load_demo_into_session(run_workflow=False)
            st.rerun()
    with c_miss:
        if st.button("DEMO: MISSING STAFFING", width="stretch", key="ds_miss_staff", disabled=not can_manage):
            load_demo_into_session(missing_source="staffing", run_workflow=False)
            st.rerun()
    with c_reset:
        if st.button("RESET DEMO DATA", width="stretch", key="ds_reset_demo", disabled=not can_manage):
            reset_demo_session()
            st.rerun()

    if bundle:
        render_kpi_strip([
            ("OVERALL RELIABILITY", bundle.reliability_status, "Deterministic classification"),
            ("DATA QUALITY SCORE", f"{bundle.data_quality_score}/100", "Weighted across 4 sources"),
            ("MISSING FEEDS", str(len(bundle.missing_feeds)), "Absent / empty / invalid"),
            ("CAN SUPPORT CONCLUSION", "YES" if bundle.can_support_reliable_conclusion else "NO", "Safety gate"),
        ])

        if bundle.degradation_reasons or bundle.recommended_corrective_actions:
            with st.expander("WHY DATA QUALITY IS DEGRADED & CORRECTIVE ACTIONS", expanded=True):
                if bundle.degradation_reasons:
                    st.markdown("**Degradation Reasons:**")
                    for r in bundle.degradation_reasons:
                        st.markdown(f"- {r}")
                if bundle.recommended_corrective_actions:
                    st.markdown("**Recommended Corrective Actions:**")
                    for a in bundle.recommended_corrective_actions:
                        st.markdown(f"- {a}")

    render_section_header("SOURCE VALIDATION & COMPLETENESS MATRIX")
    if vals:
        rows = []
        for name, _, _ in SOURCES_META:
            m = vals[name].metadata
            rows.append(
                {
                    "Source": name.upper(),
                    "Classification": m.reliability_classification.value,
                    "Status": m.status.value,
                    "Completeness": f"{m.completeness_pct}%",
                    "Quality Score": f"{m.data_quality_score}/100",
                    "File Name": m.file_name or "—",
                    "Accepted / Total": f"{m.accepted_count} / {m.record_count}",
                    "Rejected": m.rejected_count,
                    "Duplicates": m.duplicate_records,
                    "Last Successful": m.last_successful_ingestion_at or "Never",
                    "Last Attempted": m.last_attempted_ingestion_at or "—",
                }
            )
        render_table(pd.DataFrame(rows))

    render_section_header("INDEPENDENT SOURCE UPLOADERS (CSV / XLSX / XLS)")
    if not can_manage:
        st.info("Read-only view: Admin role is required to upload or modify data sources.")
    else:
        cols = st.columns(2)
        for idx, (sname, heading, cols_spec) in enumerate(SOURCES_META):
            with cols[idx % 2]:
                st.markdown(f"**{heading}**")
                st.caption(f"Required columns: {cols_spec}")
                uploaded = st.file_uploader(
                    f"Upload {sname} report",
                    type=["csv", "xlsx", "xls"],
                    key=f"uploader_{sname}",
                )
                if uploaded is not None:
                    raw_bytes = uploaded.getvalue()
                    df, is_empty, err = load_uploaded_dataframe(raw_bytes, uploaded.name, max_mb=cfg.max_upload_mb)
                    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    st.session_state["raw_sources"][sname] = SourceInput(
                        df=df,
                        file_name=uploaded.name,
                        source_timestamp=now_str,
                        upload_date=now_str,
                        is_empty_file=is_empty,
                        processing_error=err,
                    )
                    recompute_analytics_only()
                    if err:
                        st.error(err)
                    else:
                        st.success(f"Loaded '{uploaded.name}' into {sname} slot.")
                        st.rerun()

                gs_url = getattr(cfg, f"gsheet_{sname}_url", "")
                gs_ws = getattr(cfg, f"gsheet_{sname}_worksheet", sname)
                if gs_url:
                    if st.button(f"PULL {sname.upper()} FROM GOOGLE SHEETS", key=f"gs_btn_{sname}", width="stretch"):
                        df, err = load_from_google_sheet(gs_url, cfg.google_service_account_json, gs_ws)
                        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                        st.session_state["raw_sources"][sname] = SourceInput(
                            df=df,
                            file_name=f"gsheet:{sname}/{gs_ws}",
                            source_timestamp=now_str,
                            upload_date=now_str,
                            processing_error=err,
                        )
                        recompute_analytics_only()
                        st.rerun()

    render_section_header("VALIDATION WARNINGS & QUARANTINED RECORDS INSPECTOR")
    if vals:
        for sname, _, _ in SOURCES_META:
            vr = vals[sname]
            m = vr.metadata
            if m.warnings or m.errors or not vr.rejected_df.empty:
                with st.expander(f"{sname.upper()} — {m.reliability_classification.value} ({m.rejected_count} quarantined)"):
                    for e in m.errors:
                        st.error(e)
                    for w in m.warnings:
                        st.warning(w)
                    if not vr.rejected_df.empty:
                        render_table(vr.rejected_df)
