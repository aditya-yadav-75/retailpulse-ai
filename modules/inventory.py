"""03 — Inventory Intelligence page for RETAILPULSE AI."""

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


def render_inventory() -> None:
    cfg = st.session_state["app_settings"]
    theme = get_active_theme()
    p = get_palette(theme)
    bundle: AnalyticsBundle | None = st.session_state.get("analytics_bundle")
    vals = st.session_state.get("validations", {})

    render_masthead(
        kicker="03 / STOCK VALUATION, VELOCITY & REPLENISHMENT",
        title="INVENTORY INTELLIGENCE",
        meta_items=[
            f"REPORT DATE: {bundle.reporting_date if bundle else 'N/A'}",
            f"CURRENCY: {bundle.currency if bundle else cfg.currency}",
            f"SOURCE STATUS: {bundle.sources['inventory'].reliability_classification.value if bundle else 'MISSING'}",
        ],
    )

    if not bundle or not bundle.inventory.available:
        st.error("Inventory analytics unavailable: Inventory feed is missing, empty, or invalid. Missing stock is never assumed zero.")
        return

    inv = bundle.inventory
    cur = bundle.currency
    render_kpi_strip([
        ("VALIDATED SKUs", str(inv.total_skus), f"Healthy: {inv.healthy_stock_count} | Avail: {inv.stock_availability_pct}%"),
        ("STOCK VALUATION", format_currency(inv.total_stock_valuation, cur), f"Units on hand: {inv.total_units_on_hand:,}"),
        ("OUT OF STOCK", str(inv.out_of_stock_count), f"Low stock: {inv.low_stock_count} | Excess: {len(inv.excess_inventory_products)}"),
        ("TURNOVER / VELOCITY", f"{inv.inventory_turnover}x" if inv.inventory_turnover is not None else "N/A", f"Sales history days: {inv.sales_history_days}"),
    ])

    if not inv.sales_velocity_available:
        st.info("Sales velocity and days-remaining forecasts are disabled because fewer than 3 days of validated sales history are available.")

    col_l, col_r = st.columns([1.45, 1.0])
    with col_l:
        render_section_header("REPLENISHMENT & STOCKOUT RISK QUEUE")
        if inv.replenishment_requirements:
            rdf = pd.DataFrame(inv.replenishment_requirements).copy()
            rdf["est_replenish_cost"] = rdf["est_replenish_cost"].apply(lambda v: format_currency(v, cur))
            cols_show = ["product_id", "product_name", "available_stock", "reorder_level", "replenish_qty", "est_replenish_cost", "daily_velocity", "days_remaining", "urgency"]
            render_table(rdf[cols_show])
        else:
            st.success("All validated SKUs are above reorder thresholds.")
    with col_r:
        render_section_header("STOCK DISTRIBUTION BY CATEGORY")
        if inv.stock_by_category:
            sdf = pd.DataFrame([{"Category": k, "Units": v} for k, v in inv.stock_by_category.items()])
            fig = go.Figure(go.Bar(x=sdf["Category"], y=sdf["Units"], marker_color=p["text"]))
            apply_brutalist_plotly_layout(fig, theme=theme, height=290)
            st.plotly_chart(fig, width="stretch")

    if inv.excess_inventory_products:
        render_section_header("EXCESS INVENTORY CANDIDATES (>= 90% MAX CAPACITY)")
        edf = pd.DataFrame(inv.excess_inventory_products)[["product_id", "product_name", "available_stock", "maximum_stock", "daily_velocity"]]
        render_table(edf)

    inv_val = vals.get("inventory")
    if inv_val and not inv_val.accepted_df.empty:
        render_section_header("FULL VALIDATED INVENTORY LEDGER")
        render_table(
            inv_val.accepted_df[["product_id", "product_name", "category", "available_stock", "reorder_level", "maximum_stock", "unit_cost", "last_updated"]]
        )

    if inv_val and not inv_val.rejected_df.empty:
        render_section_header("QUARANTINED / INVALID INVENTORY RECORDS")
        st.warning(f"{len(inv_val.rejected_df)} invalid inventory record(s) rejected.")
        render_table(inv_val.rejected_df)
