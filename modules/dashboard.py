"""01 — Executive Overview page for RETAILPULSE AI."""

from __future__ import annotations

from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core.formatting import format_currency
from core.models import AnalyticsBundle
from core.security import escape_html
from modules.state_helpers import (
    check_user_permission,
    get_active_theme,
    load_demo_into_session,
    recompute_analytics_only,
    run_full_workflow_in_session,
)
from modules.styles import (
    apply_brutalist_plotly_layout,
    get_palette,
    render_kpi_strip,
    render_masthead,
    render_section_header,
    render_table,
)


def render_overview() -> None:
    theme = get_active_theme()
    p = get_palette(theme)
    bundle: AnalyticsBundle | None = st.session_state.get("analytics_bundle")

    if bundle is None:
        render_masthead("RETAILPULSE / DAILY OPERATIONS", "NO DATA LOADED", ["STATUS: WAITING FOR INPUT"])
        st.info("Load demonstration data or upload operational reports in Data Sources.")
        return

    cur = bundle.currency
    last_wf = st.session_state.get("last_workflow_log")
    wf_status = last_wf.status if last_wf else "READY"

    render_masthead(
        kicker="RETAILPULSE / DAILY OPERATIONS",
        title="EXECUTIVE BRIEFING TERMINAL",
        meta_items=[
            f"REPORT DATE: {bundle.reporting_date}",
            f"PERIOD: {bundle.reporting_period}",
            f"CURRENCY: {cur}",
            f"QUALITY SCORE: {bundle.data_quality_score}/100 ({bundle.reliability_status})",
            f"WORKFLOW: {wf_status}",
        ],
    )

    if bundle.is_synthetic_demo:
        st.markdown(
            f'<div class="rp-notice"><strong>SYNTHETIC DEMONSTRATION DATA ({escape_html(cur)})</strong> — '
            'Figures are generated for Case Study 175 evaluation and are never presented as production store records.</div>',
            unsafe_allow_html=True,
        )

    # Clean two-row control grid (zero spacer hacks, bottom-aligned controls)
    c_d1, c_d2 = st.columns(2, vertical_alignment="bottom")
    with c_d1:
        cur_start = date.fromisoformat(st.session_state.get("period_start_date", bundle.reporting_date))
        new_start = st.date_input("TREND START DATE", value=cur_start, key="ov_start_date")
    with c_d2:
        cur_end = date.fromisoformat(st.session_state["reporting_date"])
        new_end = st.date_input("REPORTING DATE", value=cur_end, key="ov_end_date")

    if (new_start.isoformat() != st.session_state.get("period_start_date")) or (new_end.isoformat() != st.session_state["reporting_date"]):
        if new_start <= new_end:
            st.session_state["period_start_date"] = new_start.isoformat()
            st.session_state["reporting_date"] = new_end.isoformat()
            recompute_analytics_only()
            st.rerun()
        else:
            st.warning("Trend start date must be on or before reporting date.")

    can_gen = check_user_permission("generate_reports")
    can_sources = check_user_permission("manage_data_sources")
    c_run, c_reload, c_sim = st.columns(3, vertical_alignment="bottom")
    with c_run:
        if st.button("EXECUTE DAILY WORKFLOW", type="primary", width="stretch", key="ov_exec_wf", disabled=not can_gen):
            with st.spinner("Executing 15-step validation, analytics & AI workflow..."):
                run_full_workflow_in_session(trigger_type="manual")
            st.rerun()
    with c_reload:
        if st.button("RELOAD DEMO DATA", width="stretch", key="ov_reload_demo", disabled=not can_sources):
            load_demo_into_session(run_workflow=False)
            st.rerun()
    with c_sim:
        if st.button("SIMULATE MISSING FEED", width="stretch", key="ov_sim_missing", disabled=not can_sources):
            load_demo_into_session(missing_source="inventory", run_workflow=False)
            st.rerun()

    # 8 Primary KPIs across two equal-width 4-column typographic strips
    s = bundle.sales
    inv = bundle.inventory
    wf = bundle.workforce
    fb = bundle.feedback

    rev_val = format_currency(s.total_revenue, cur) if s.available else "N/A"
    rev_sub = f"Gross: {format_currency(s.gross_revenue, cur)}" if s.available else "Sales feed unavailable"

    chg_val = f"{s.revenue_growth_pct:+.2f}%" if s.available and s.revenue_growth_pct is not None else "N/A"
    chg_sub = (
        f"vs {bundle.comparison.previous_date}"
        if bundle.comparison and bundle.comparison.comparable and s.revenue_growth_pct is not None
        else "Prior period unavailable"
    )

    tx_val = f"{s.total_transactions:,}" if s.available and s.total_transactions is not None else "N/A"
    tx_sub = f"Units sold: {s.total_units_sold:,}" if s.available and s.total_units_sold is not None else "Sales feed unavailable"

    atv_val = format_currency(s.average_transaction_value, cur) if s.available else "N/A"
    atv_sub = f"ASP: {format_currency(s.average_selling_price, cur)}" if s.available else "No order baseline"

    render_kpi_strip([
        ("NET REVENUE", rev_val, rev_sub),
        ("REVENUE GROWTH", chg_val, chg_sub),
        ("TRANSACTIONS / UNITS", f"{tx_val} / {s.total_units_sold if s.available else 'N/A'}", tx_sub),
        ("AVG TRANSACTION VALUE", atv_val, atv_sub),
    ])

    inv_avail = f"{inv.stock_availability_pct}%" if inv.available and inv.stock_availability_pct is not None else "N/A"
    inv_sub = f"OOS: {inv.out_of_stock_count} | Low: {inv.low_stock_count}" if inv.available else "Inventory unavailable"

    wf_att = f"{wf.attendance_percentage}%" if wf.available and wf.attendance_percentage is not None else "N/A"
    wf_sub = f"Present: {wf.present_employees}/{wf.scheduled_employees} (Unk: {wf.unknown_status_employees})" if wf.available else "Staffing unavailable"

    fb_rat = f"{fb.average_rating}/5.0" if fb.available and fb.average_rating is not None else "N/A"
    fb_sub = f"Negative: {fb.negative_pct}% ({fb.total_feedback} reviews)" if fb.available and fb.negative_pct is not None else "Feedback unavailable"

    dq_val = f"{bundle.data_quality_score}/100"
    dq_sub = f"Status: {bundle.reliability_status} | Missing: {len(bundle.missing_feeds)}"

    render_kpi_strip([
        ("INVENTORY AVAILABILITY", inv_avail, inv_sub),
        ("WORKFORCE ATTENDANCE", wf_att, wf_sub),
        ("CUSTOMER RATING", fb_rat, fb_sub),
        ("DATA QUALITY SCORE", dq_val, dq_sub),
    ])

    # Source Reliability Table
    render_section_header("00 / SOURCE RELIABILITY & QUALITY AUDIT")
    src_rows = [
        {
            "Feed": name.upper(),
            "Classification": m.reliability_classification.value,
            "Completeness": f"{m.completeness_pct}%",
            "Quality Score": f"{m.data_quality_score}/100",
            "Accepted / Total": f"{m.accepted_count} / {m.record_count}",
            "Rejected": m.rejected_count,
            "Duplicates": m.duplicate_records,
            "Last Successful": m.last_successful_ingestion_at or "Never",
        }
        for name, m in bundle.sources.items()
    ]
    render_table(pd.DataFrame(src_rows))

    # 01 / REVENUE & PAYMENT PERFORMANCE
    render_section_header("01 / REVENUE, CATEGORY & PAYMENT PERFORMANCE")
    if s.available and s.daily_revenue_trend:
        col_a, col_b, col_c = st.columns([1.3, 1.0, 1.0])
        with col_a:
            tdf = pd.DataFrame(s.daily_revenue_trend)
            colors_bar = [p["accent"] if d == bundle.reporting_date else p["text"] for d in tdf["date"]]
            fig = go.Figure(
                go.Bar(
                    x=tdf["date"],
                    y=tdf["revenue"],
                    marker_color=colors_bar,
                    hovertemplate="%{x}<br>" + cur + " %{y:,.2f}<extra></extra>",
                )
            )
            apply_brutalist_plotly_layout(fig, theme=theme, height=280, title=f"DAILY REVENUE TREND ({cur})")
            st.plotly_chart(fig, width="stretch")
        with col_b:
            if s.revenue_by_category:
                cat_df = pd.DataFrame([{"Category": k, "Revenue": v} for k, v in s.revenue_by_category.items()])
                fig_cat = go.Figure(
                    go.Bar(
                        x=cat_df["Revenue"],
                        y=cat_df["Category"],
                        orientation="h",
                        marker_color=p["text"],
                        hovertemplate="%{y}<br>" + cur + " %{x:,.2f}<extra></extra>",
                    )
                )
                apply_brutalist_plotly_layout(fig_cat, theme=theme, height=280, title=f"REVENUE BY CATEGORY ({cur})")
                st.plotly_chart(fig_cat, width="stretch")
            else:
                st.warning("No category breakdown for selected date.")
        with col_c:
            if s.payment_method_distribution:
                pm_df = pd.DataFrame([{"Method": k, "Share": v["share_pct"], "Revenue": v["revenue"]} for k, v in s.payment_method_distribution.items()])
                fig_pm = go.Figure(
                    go.Bar(
                        x=pm_df["Method"],
                        y=pm_df["Share"],
                        marker_color=p["muted"],
                        hovertemplate="%{x}<br>%{y:.1f}%<extra></extra>",
                    )
                )
                apply_brutalist_plotly_layout(fig_pm, theme=theme, height=280, title="PAYMENT MIX (%)")
                st.plotly_chart(fig_pm, width="stretch")
            else:
                st.info("No payment distribution for selected date.")
    else:
        st.error("01 / REVENUE PERFORMANCE UNAVAILABLE — Sales source feed is missing or invalid.")

    # 02 / PRODUCT PERFORMANCE
    render_section_header("02 / PRODUCT PERFORMANCE")
    if s.available and s.best_selling_products:
        c_top, c_low = st.columns(2)
        with c_top:
            st.markdown("**TOP-SELLING PRODUCTS**")
            top_df = pd.DataFrame(s.best_selling_products).copy()
            top_df["revenue"] = top_df["revenue"].apply(lambda v: format_currency(v, cur))
            render_table(top_df[["product_id", "product_name", "units", "revenue"]])
        with c_low:
            st.markdown("**LOWEST-PERFORMING PRODUCTS**")
            low_df = pd.DataFrame(s.lowest_performing_products).copy()
            low_df["revenue"] = low_df["revenue"].apply(lambda v: format_currency(v, cur))
            render_table(low_df[["product_id", "product_name", "units", "revenue"]])
    else:
        st.warning("Product performance is unavailable for the selected reporting date.")

    # 03 / INVENTORY & 04 / WORKFORCE & 05 / CUSTOMER EXPERIENCE CHARTS
    c_i, c_w, c_f = st.columns(3)
    with c_i:
        render_section_header("03 / INVENTORY HEALTH")
        if inv.available:
            fig_inv = go.Figure(
                go.Bar(
                    x=["Healthy", "Low Stock", "Out of Stock"],
                    y=[inv.healthy_stock_count or 0, inv.low_stock_count or 0, inv.out_of_stock_count or 0],
                    marker_color=[p["success"], p["warning"], p["accent"]],
                )
            )
            apply_brutalist_plotly_layout(fig_inv, theme=theme, height=240, title="SKU STOCK STATUS")
            st.plotly_chart(fig_inv, width="stretch")
        else:
            st.error("Inventory feed unavailable.")
    with c_w:
        render_section_header("04 / WORKFORCE COVERAGE")
        if wf.available:
            fig_wf = go.Figure(
                go.Bar(
                    x=["Present", "Absent", "Unknown"],
                    y=[wf.present_employees or 0, wf.absent_employees or 0, wf.unknown_status_employees or 0],
                    marker_color=[p["text"], p["accent"], p["muted"]],
                )
            )
            apply_brutalist_plotly_layout(fig_wf, theme=theme, height=240, title="ATTENDANCE BREAKDOWN")
            st.plotly_chart(fig_wf, width="stretch")
        else:
            st.error("Workforce feed unavailable.")
    with c_f:
        render_section_header("05 / CUSTOMER SENTIMENT")
        if fb.available and (fb.total_feedback or 0) > 0:
            fig_fb = go.Figure(
                go.Bar(
                    x=["Positive", "Neutral", "Negative"],
                    y=[fb.positive_count or 0, fb.neutral_count or 0, fb.negative_count or 0],
                    marker_color=[p["success"], p["muted"], p["accent"]],
                )
            )
            apply_brutalist_plotly_layout(fig_fb, theme=theme, height=240, title="FEEDBACK SENTIMENT")
            st.plotly_chart(fig_fb, width="stretch")
        else:
            st.error("Customer feedback unavailable.")

    # 06 / OPERATIONAL PRIORITIES
    render_section_header("06 / OPERATIONAL RISKS & PRIORITIES")
    if bundle.exceptions:
        exc_df = pd.DataFrame([e.model_dump() for e in bundle.exceptions])
        render_table(exc_df[["severity", "domain", "title", "detail", "metric_ref"]])
    else:
        st.info("No operational exceptions flagged.")
