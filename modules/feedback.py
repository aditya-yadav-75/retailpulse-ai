"""05 — Customer Insights & Sentiment Analysis page for RETAILPULSE AI."""

from __future__ import annotations

from typing import Any, Dict, Optional

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from ai.ai_analyzer import classify_feedback_with_gemini
from config.settings import AppSettings, get_gemini_api_key
from core.analytics import build_analytics_bundle
from core.auth import require_permission
from core.database import get_latest_valid_kpi_before
from core.models import AnalyticsBundle
from core.security import escape_html
from modules.state_helpers import check_user_permission, get_active_theme, get_current_user
from modules.styles import (
    apply_brutalist_plotly_layout,
    get_palette,
    render_kpi_strip,
    render_masthead,
    render_section_header,
    render_table,
)


def execute_ai_feedback_classification(
    actor_user: Optional[Dict[str, Any]],
    bundle: AnalyticsBundle,
    vals: Dict[str, Any],
    cfg: AppSettings,
    api_key: str,
    period_start_date: Optional[str] = None,
    expected_shift_minimums: Optional[Dict[str, int]] = None,
) -> Optional[AnalyticsBundle]:
    """RBAC-enforced execution helper for live Gemini customer feedback classification."""
    require_permission(actor_user, "generate_reports")
    fb_val = vals.get("feedback")
    if not fb_val or fb_val.accepted_df.empty:
        return None
    day_fb = fb_val.accepted_df[fb_val.accepted_df["feedback_date_parsed"] == bundle.reporting_date]
    ai_map = classify_feedback_with_gemini(
        day_fb,
        api_key,
        cfg.gemini_model,
        cfg.offline_demo_mode,
        timeout_seconds=cfg.gemini_timeout_seconds,
        actor_user=actor_user,
    )
    if not ai_map:
        return None
    prev = get_latest_valid_kpi_before(bundle.reporting_date)
    return build_analytics_bundle(
        vals,
        bundle.reporting_date,
        currency=cfg.currency,
        period_start_date=period_start_date,
        previous_snapshot=prev,
        expected_shift_minimums=expected_shift_minimums,
        ai_feedback_classifications=ai_map,
    )


def render_feedback() -> None:
    cfg = st.session_state["app_settings"]
    theme = get_active_theme()
    p = get_palette(theme)
    bundle: AnalyticsBundle | None = st.session_state.get("analytics_bundle")
    vals = st.session_state.get("validations", {})

    render_masthead(
        kicker="05 / VOICE OF CUSTOMER & SENTIMENT",
        title="CUSTOMER INSIGHTS",
        meta_items=[
            f"REPORT DATE: {bundle.reporting_date if bundle else 'N/A'}",
            f"SOURCE STATUS: {bundle.sources['feedback'].reliability_classification.value if bundle else 'MISSING'}",
        ],
    )

    if not bundle or not bundle.feedback.available:
        st.error("Customer feedback analytics unavailable: Feedback feed is missing, empty, or invalid.")
        return

    fb = bundle.feedback
    render_kpi_strip([
        ("AVERAGE RATING", f"{fb.average_rating}/5.0" if fb.average_rating is not None else "N/A", "Scale 1.0 to 5.0"),
        ("TOTAL FEEDBACK", str(fb.total_feedback), "Validated current-day entries"),
        ("POSITIVE SHARE", f"{fb.positive_pct}%" if fb.positive_pct is not None else "N/A", f"Count: {fb.positive_count}"),
        ("NEGATIVE SHARE", f"{fb.negative_pct}%" if fb.negative_pct is not None else "N/A", f"Neutral: {fb.neutral_pct}%"),
    ])

    st.markdown(
        f"<div class='rp-notice'><strong>CLASSIFICATION PROVENANCE:</strong> {escape_html(fb.sentiment_method)} "
        "| Customer comments are treated strictly as untrusted input; embedded instructions are never executed.</div>",
        unsafe_allow_html=True,
    )

    api_key = get_gemini_api_key(st.session_state.get("api_key_override", ""))
    can_classify_ai = check_user_permission("generate_reports")
    user = get_current_user()
    if not can_classify_ai:
        st.info("Read-only Analyst view: Manager or Admin role is required to invoke live Gemini sentiment classification.")
    elif not cfg.offline_demo_mode and api_key:
        if st.button("RUN GEMINI SENTIMENT & THEME CLASSIFICATION"):
            try:
                with st.spinner("Classifying feedback with Gemini (untrusted-data isolation active)..."):
                    updated_bundle = execute_ai_feedback_classification(
                        actor_user=user,
                        bundle=bundle,
                        vals=vals,
                        cfg=cfg,
                        api_key=api_key,
                        period_start_date=st.session_state.get("period_start_date"),
                        expected_shift_minimums=st.session_state.get("expected_shift_minimums") or None,
                    )
                if updated_bundle:
                    st.session_state["analytics_bundle"] = updated_bundle
                    st.rerun()
                else:
                    st.warning("Gemini sentiment classification returned no result; retained deterministic baseline.")
            except PermissionError as exc:
                st.error(str(exc))

    c1, c2 = st.columns(2)
    with c1:
        render_section_header("COMPLAINT THEMES (TRACEABLE)")
        if fb.common_complaint_themes:
            tdf = pd.DataFrame(fb.common_complaint_themes)
            fig = go.Figure(go.Bar(x=tdf["count"], y=tdf["theme"], orientation="h", marker_color=p["accent"]))
            apply_brutalist_plotly_layout(fig, theme=theme, height=240)
            st.plotly_chart(fig, width="stretch")
            render_table(tdf)
        else:
            st.info("No complaint themes detected.")

    with c2:
        render_section_header("COMPLAINT CATEGORIES (DELIVERY / PRODUCT / SERVICE)")
        cat_counts = pd.DataFrame(
            [
                {"Category": "Delivery", "Count": len(fb.delivery_complaints)},
                {"Category": "Product", "Count": len(fb.product_complaints)},
                {"Category": "Service", "Count": len(fb.service_complaints)},
            ]
        )
        fig_c = go.Figure(go.Bar(x=cat_counts["Category"], y=cat_counts["Count"], marker_color=p["text"]))
        apply_brutalist_plotly_layout(fig_c, theme=theme, height=240)
        st.plotly_chart(fig_c, width="stretch")
        if fb.common_positive_themes:
            render_table(pd.DataFrame(fb.common_positive_themes))

    render_section_header("INSPECT RECORDS BY COMPLAINT CATEGORY")
    tab_d, tab_p, tab_s = st.tabs(["DELIVERY COMPLAINTS", "PRODUCT COMPLAINTS", "SERVICE COMPLAINTS"])
    with tab_d:
        if fb.delivery_complaints:
            render_table(pd.DataFrame(fb.delivery_complaints))
        else:
            st.info("No delivery-related complaints.")
    with tab_p:
        if fb.product_complaints:
            render_table(pd.DataFrame(fb.product_complaints))
        else:
            st.info("No product-related complaints.")
    with tab_s:
        if fb.service_complaints:
            render_table(pd.DataFrame(fb.service_complaints))
        else:
            st.info("No service-related complaints.")

    fb_val = vals.get("feedback")
    if fb_val and not fb_val.accepted_df.empty:
        render_section_header("ALL VALIDATED FEEDBACK RECORDS (7-DAY WINDOW)")
        render_table(
            fb_val.accepted_df[["feedback_id", "feedback_date_parsed", "customer_rating", "category", "channel", "feedback_text"]]
        )
    if fb_val and not fb_val.rejected_df.empty:
        render_section_header("REJECTED FEEDBACK RECORDS")
        render_table(fb_val.rejected_df)
