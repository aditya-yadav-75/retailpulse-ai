"""02 — Sales Analytics page for RETAILPULSE AI."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core.formatting import format_currency
from core.models import AnalyticsBundle
from modules.state_helpers import get_active_theme
from modules.styles import (
    apply_brutalist_plotly_layout,
    get_palette,
    render_kpi_strip,
    render_masthead,
    render_section_header,
    render_table,
)


def render_sales() -> None:
    cfg = st.session_state["app_settings"]
    theme = get_active_theme()
    p = get_palette(theme)
    bundle: AnalyticsBundle | None = st.session_state.get("analytics_bundle")
    vals = st.session_state.get("validations", {})

    render_masthead(
        kicker="02 / REVENUE & TRANSACTION ANALYTICS",
        title="SALES PERFORMANCE",
        meta_items=[
            f"REPORT DATE: {bundle.reporting_date if bundle else 'N/A'}",
            f"CURRENCY: {bundle.currency if bundle else cfg.currency}",
            f"SOURCE STATUS: {bundle.sources['sales'].reliability_classification.value if bundle else 'MISSING'}",
        ],
    )

    if not bundle or not bundle.sales.available:
        st.error("Sales analytics unavailable: Sales feed is missing, empty, or failed validation.")
        return

    s = bundle.sales
    cur = bundle.currency
    render_kpi_strip([
        ("NET REVENUE", format_currency(s.total_revenue, cur), f"Gross: {format_currency(s.gross_revenue, cur)}"),
        ("DISCOUNTS / REFUNDS", format_currency(s.total_discounts, cur), f"Refunds: {s.refund_count} ({format_currency(s.refund_amount, cur)})"),
        ("REVENUE GROWTH", f"{s.revenue_growth_pct:+.2f}%" if s.revenue_growth_pct is not None else "N/A", f"Prev: {format_currency(s.previous_revenue, cur)}"),
        ("ATV / ASP", format_currency(s.average_transaction_value, cur), f"ASP: {format_currency(s.average_selling_price, cur)} | Orders: {s.total_transactions}"),
    ])

    st.markdown(
        f"<div class='rp-notice'><strong>NUMERICAL INTEGRITY RULES:</strong> "
        f"Gross = Σ(qty × unit_price). Net = Σ(total_amount) after discounts & valid refunds. "
        f"Zero-value transactions today: {s.zero_value_transactions}. Rejected rows are quarantined below and excluded from all totals.</div>",
        unsafe_allow_html=True,
    )

    col1, col2 = st.columns([1.4, 1.0])
    with col1:
        render_section_header("DAILY & WEEKLY REVENUE TREND")
        if s.daily_revenue_trend:
            tdf = pd.DataFrame(s.daily_revenue_trend)
            fig = go.Figure(
                go.Scatter(
                    x=tdf["date"],
                    y=tdf["revenue"],
                    mode="lines+markers",
                    line=dict(color=p["text"], width=2),
                    marker=dict(
                        color=[p["accent"] if d == bundle.reporting_date else p["text"] for d in tdf["date"]],
                        size=8,
                    ),
                    hovertemplate="%{x}<br>" + cur + " %{y:,.2f}<extra></extra>",
                )
            )
            apply_brutalist_plotly_layout(fig, theme=theme, height=290)
            st.plotly_chart(fig, width="stretch")
            if s.weekly_revenue_summary:
                ws = s.weekly_revenue_summary
                st.caption(
                    f"Window Summary ({ws['days_covered']} day(s)): Total {format_currency(ws['total_revenue'], cur)} | "
                    f"Avg Daily {format_currency(ws['avg_daily_revenue'], cur)} | Orders: {ws['total_transactions']}"
                )
        else:
            st.info("No multi-day revenue trend records available.")

    with col2:
        render_section_header("PAYMENT METHOD DISTRIBUTION")
        if s.payment_method_distribution:
            pm_rows = [
                {
                    "Method": k,
                    "Transactions": v["transactions"],
                    "Revenue": format_currency(v["revenue"], cur),
                    "Share (%)": v["share_pct"],
                }
                for k, v in s.payment_method_distribution.items()
            ]
            render_table(pd.DataFrame(pm_rows))
        else:
            st.info("No payment distribution for reporting date.")

    render_section_header("CATEGORY & PRODUCT BREAKDOWN")
    c_cat, c_prod = st.columns([1.0, 1.4])
    with c_cat:
        if s.revenue_by_category:
            cdf = pd.DataFrame([{"Category": k, "Revenue": v} for k, v in s.revenue_by_category.items()])
            fig_cat = go.Figure(
                go.Bar(
                    x=cdf["Revenue"],
                    y=cdf["Category"],
                    orientation="h",
                    marker_color=p["text"],
                    hovertemplate="%{y}<br>" + cur + " %{x:,.2f}<extra></extra>",
                )
            )
            apply_brutalist_plotly_layout(fig_cat, theme=theme, height=280, title=f"REVENUE BY CATEGORY ({cur})")
            st.plotly_chart(fig_cat, width="stretch")
    with c_prod:
        if s.revenue_by_product:
            pdf = pd.DataFrame(s.revenue_by_product).copy()
            pdf["revenue"] = pdf["revenue"].apply(lambda v: format_currency(v, cur))
            render_table(pdf)

    sales_val = vals.get("sales")
    if sales_val and not sales_val.rejected_df.empty:
        render_section_header("QUARANTINED / REJECTED SALES RECORDS")
        st.warning(f"{len(sales_val.rejected_df)} sales record(s) were rejected by validation and excluded from KPIs.")
        render_table(sales_val.rejected_df)
