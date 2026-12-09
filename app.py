"""RETAILPULSE AI — Streamlit Entrypoint.

Case Study 175 | AI and Prompt Engineering | ITM Skills University
Architecture: Code Calculates. AI Interprets. Validation Verifies. Humans Approve.
"""

from __future__ import annotations

import streamlit as st

from core.scheduler import get_scheduler_manager
from modules.automation import render_automation
from modules.daily_brief import render_daily_brief
from modules.dashboard import render_overview
from modules.data_sources import render_data_sources
from modules.feedback import render_feedback
from modules.inventory import render_inventory
from modules.sales import render_sales
from modules.settings import render_settings
from modules.state_helpers import get_active_theme, init_session_state
from modules.styles import inject_brutalist_css
from modules.validation_lab import render_validation_lab
from modules.workforce import render_workforce

st.set_page_config(
    page_title="RETAILPULSE — Operations Intelligence",
    page_icon="▪",
    layout="wide",
    initial_sidebar_state="expanded",
)

init_session_state()
get_scheduler_manager()

cfg = st.session_state["app_settings"]
active_theme = get_active_theme()
inject_brutalist_css(theme=active_theme)

NAV_PAGES = {
    "01 — Overview": render_overview,
    "02 — Sales": render_sales,
    "03 — Inventory": render_inventory,
    "04 — Workforce": render_workforce,
    "05 — Customer Insights": render_feedback,
    "06 — Daily Intelligence": render_daily_brief,
    "07 — Data Sources": render_data_sources,
    "08 — Automation": render_automation,
    "09 — Validation Lab": render_validation_lab,
    "10 — Settings": render_settings,
}

with st.sidebar:
    st.markdown('<div class="rp-wordmark">RETAILPULSE</div>', unsafe_allow_html=True)
    st.markdown('<div class="rp-subtitle">OPERATIONS INTELLIGENCE</div>', unsafe_allow_html=True)

    selected_page = st.radio(
        "NAVIGATION",
        options=list(NAV_PAGES.keys()),
        label_visibility="collapsed",
        key="nav_selected_page",
    )

    bundle = st.session_state.get("analytics_bundle")
    st.markdown("---")
    st.markdown(
        f"<div class='rp-mono' style='font-size:10.5px;line-height:1.7;'>"
        f"DATE: {st.session_state['reporting_date']}<br>"
        f"CURRENCY: {cfg.currency}<br>"
        f"THEME: {active_theme.upper()}<br>"
        f"MODE: {'OFFLINE DEMO' if cfg.offline_demo_mode else cfg.gemini_model}<br>"
        f"RELIABILITY: {bundle.reliability_status if bundle else 'N/A'}<br>"
        f"QUALITY: {bundle.data_quality_score if bundle else 0}/100</div>",
        unsafe_allow_html=True,
    )

with st.container(key=f"rp_page_{selected_page}"):
    NAV_PAGES[selected_page]()
