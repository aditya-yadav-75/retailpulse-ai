"""RETAILPULSE AI — Streamlit Entrypoint with RBAC & Production Safety.

Case Study 175 | AI and Prompt Engineering | ITM Skills University
Architecture: Code Calculates. AI Interprets. Validation Verifies. Humans Approve.
"""

from __future__ import annotations

import streamlit as st

from config.settings import validate_production_startup
from core.auth import (
    NAV_PAGE_PERMISSIONS,
    authenticate_demo_persona,
    authenticate_user,
    bootstrap_initial_admin,
    count_users,
    create_user,
    has_permission,
)
from core.scheduler import get_scheduler_manager
from core.security import escape_html, redact_secrets
from modules.automation import render_automation
from modules.daily_brief import render_daily_brief
from modules.dashboard import render_overview
from modules.data_sources import render_data_sources
from modules.feedback import render_feedback
from modules.inventory import render_inventory
from modules.sales import render_sales
from modules.settings import render_settings
from modules.state_helpers import (
    ensure_app_settings,
    get_active_theme,
    get_current_user,
    init_session_state,
)
from modules.styles import inject_brutalist_css, render_masthead, render_section_header
from modules.validation_lab import render_validation_lab
from modules.workforce import render_workforce

st.set_page_config(
    page_title="RETAILPULSE — Operations Intelligence",
    page_icon="▪",
    layout="wide",
    initial_sidebar_state="expanded",
)

# 1. Resolve settings & Production Fail-Closed Startup Gate BEFORE any DB init
cfg = ensure_app_settings()
active_theme = get_active_theme()
inject_brutalist_css(theme=active_theme)

prod_ok, prod_issues = validate_production_startup(cfg)
if not prod_ok:
    render_masthead(
        "RETAILPULSE // STARTUP BLOCKED",
        "INVALID PRODUCTION CONFIGURATION",
        [f"ENVIRONMENT: {cfg.app_env.upper()}"],
    )
    for issue in prod_issues:
        st.error(redact_secrets(issue))
    st.stop()

try:
    init_session_state()
    get_scheduler_manager()
except Exception as exc:
    render_masthead(
        "RETAILPULSE // STARTUP BLOCKED",
        "DATABASE INITIALIZATION FAILED",
        [f"ENVIRONMENT: {cfg.app_env.upper()}"],
    )
    st.error(redact_secrets(f"Application initialization blocked ({type(exc).__name__}): {exc}"))
    st.stop()

# 2. Authentication & Initial Admin Provisioning Gate
current_user = get_current_user()
if current_user is None:
    render_masthead(
        "RETAILPULSE // ACCESS CONTROL",
        "OPERATIONS TERMINAL SIGN IN",
        [
            f"ENVIRONMENT: {cfg.app_env.upper()}",
            f"THEME: {active_theme.upper()}",
            "AUTH: REQUIRED",
        ],
    )

    user_count = count_users()
    if user_count == 0:
        ok_boot, boot_msg = bootstrap_initial_admin()
        if not ok_boot:
            st.warning(boot_msg)
            if not cfg.is_production:
                render_section_header("LOCAL INITIAL ADMINISTRATOR PROVISIONING")
                with st.form("bootstrap_admin_form"):
                    adm_user = st.text_input("Admin Username", value="admin")
                    adm_name = st.text_input("Full Name", value="Store Administrator")
                    adm_pw = st.text_input("Initial Password (min 8 chars)", type="password")
                    adm_pw2 = st.text_input("Confirm Password", type="password")
                    if st.form_submit_button("CREATE INITIAL ADMIN", type="primary"):
                        if adm_pw != adm_pw2:
                            st.error("Passwords do not match.")
                        else:
                            try:
                                create_user(adm_user, adm_name, "Admin", adm_pw)
                                st.success(f"Admin account '{adm_user.strip().lower()}' created. Sign in below.")
                                st.rerun()
                            except ValueError as exc:
                                st.error(str(exc))

    col_login, col_demo = st.columns([1.2, 1.0])
    with col_login:
        render_section_header("AUTHENTICATED SIGN IN")
        with st.form("login_form"):
            u_in = st.text_input("Username")
            p_in = st.text_input("Password", type="password")
            if st.form_submit_button("SIGN IN", type="primary", width="stretch"):
                user_obj = authenticate_user(u_in, p_in)
                if user_obj:
                    st.session_state["auth_user"] = user_obj
                    st.rerun()
                else:
                    st.error("Invalid username or password.")

    with col_demo:
        if not cfg.is_production and cfg.offline_demo_mode:
            render_section_header("LOCAL DEMONSTRATION ACCESS (NON-PRODUCTION)")
            st.markdown(
                "<div class='rp-notice'><strong>EVALUATION SANDBOX:</strong> "
                "One-click demo personas are available ONLY in local Offline Demonstration Mode and are disabled in production.</div>",
                unsafe_allow_html=True,
            )
            d_c1, d_c2, d_c3 = st.columns(3)
            if d_c1.button("DEMO ADMIN", width="stretch", key="demo_login_admin"):
                st.session_state["auth_user"] = authenticate_demo_persona("Admin", cfg.is_production, cfg.offline_demo_mode)
                st.rerun()
            if d_c2.button("DEMO MANAGER", width="stretch", key="demo_login_mgr"):
                st.session_state["auth_user"] = authenticate_demo_persona("Manager", cfg.is_production, cfg.offline_demo_mode)
                st.rerun()
            if d_c3.button("DEMO ANALYST", width="stretch", key="demo_login_anl"):
                st.session_state["auth_user"] = authenticate_demo_persona("Analyst", cfg.is_production, cfg.offline_demo_mode)
                st.rerun()
    st.stop()

# 3. Authenticated Application Navigation (Role-Filtered)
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

allowed_pages = [
    page_name
    for page_name in NAV_PAGES
    if has_permission(current_user, NAV_PAGE_PERMISSIONS[page_name])
]
# Allow Manager access to 08 — Automation strictly for approved email delivery if desired?
# Spec: Manager has Operational dashboards, Sales/Inventory, Workforce/Customer, Report generation, Approvals, Delivery (in 06), while Automation controls & Config are Admin.
if not allowed_pages:
    st.error("Your role has no permitted pages.")
    st.stop()

with st.sidebar:
    st.markdown('<div class="rp-wordmark">RETAILPULSE</div>', unsafe_allow_html=True)
    st.markdown('<div class="rp-subtitle">OPERATIONS INTELLIGENCE</div>', unsafe_allow_html=True)

    selected_page = st.radio(
        "NAVIGATION",
        options=allowed_pages,
        label_visibility="collapsed",
        key="nav_selected_page",
    )

    bundle = st.session_state.get("analytics_bundle")
    active_brief = st.session_state.get("ai_brief")
    if cfg.offline_demo_mode:
        ai_mode_label = "OFFLINE DEMO"
    elif active_brief and active_brief.mode == "fallback_error":
        ai_mode_label = f"FALLBACK ERROR ({escape_html(cfg.gemini_model)})"
    elif active_brief and active_brief.mode == "gemini_live":
        ai_mode_label = f"GEMINI LIVE ({escape_html(cfg.gemini_model)})"
    else:
        ai_mode_label = escape_html(cfg.gemini_model)
    st.markdown("---")
    st.markdown(
        f"<div class='rp-mono' style='font-size:10.5px;line-height:1.7;'>"
        f"USER: {escape_html(current_user['username'])} ({escape_html(current_user['role']).upper()})<br>"
        f"DATE: {escape_html(st.session_state['reporting_date'])}<br>"
        f"CURRENCY: {escape_html(cfg.currency)}<br>"
        f"THEME: {escape_html(active_theme.upper())}<br>"
        f"MODE: {ai_mode_label}<br>"
        f"RELIABILITY: {escape_html(bundle.reliability_status if bundle else 'N/A')}<br>"
        f"QUALITY: {bundle.data_quality_score if bundle else 0}/100</div>",
        unsafe_allow_html=True,
    )
    if st.button("SIGN OUT", width="stretch", key="sidebar_signout"):
        st.session_state["auth_user"] = None
        st.rerun()

with st.container(key=f"rp_page_{selected_page}"):
    NAV_PAGES[selected_page]()
