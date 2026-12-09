"""10 — System Configuration & User Management Centre (Settings) for RETAILPULSE AI."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ai.gemini_client import GeminiClient, GeminiClientError
from config.settings import (
    APP_VERSION,
    get_gemini_api_key,
    get_google_service_account_dict,
    get_smtp_password,
    save_settings,
)
from core.auth import (
    VALID_ROLES,
    change_password,
    create_user,
    list_users,
    set_user_active_and_role,
)
from core.database import get_database_health, list_workflow_executions
from core.emailer import get_email_configuration_status, test_smtp_connection
from core.formatting import SUPPORTED_CURRENCIES
from core.scheduler import get_scheduler_manager
from core.sheets_connector import test_gsheet_connection
from modules.state_helpers import (
    check_user_permission,
    get_active_theme,
    get_current_user,
    recompute_analytics_only,
    set_active_theme,
)
from modules.styles import (
    render_kpi_strip,
    render_masthead,
    render_section_header,
    render_table,
)


def render_settings() -> None:
    if not check_user_permission("manage_settings"):
        st.error("Access Denied: Administrator role is required to access System Settings.")
        return

    cfg = st.session_state["app_settings"]
    user = get_current_user()
    active_theme = get_active_theme()
    api_key_active = get_gemini_api_key(st.session_state.get("api_key_override", ""))
    smtp_pass_active = get_smtp_password(st.session_state.get("smtp_password_override", ""))
    db_health = get_database_health()
    sched_status = get_scheduler_manager().get_status()
    wf_runs = list_workflow_executions(limit=10)
    last_ok_wf = next((w for w in wf_runs if w["status"] in {"SUCCESS", "PARTIAL"}), None)

    ai_status = "OFFLINE DEMO" if cfg.offline_demo_mode else ("KEY CONFIGURED" if api_key_active else "API KEY MISSING")

    render_masthead(
        kicker="10 / SYSTEM CONFIGURATION & ACCESS CENTRE",
        title="SETTINGS",
        meta_items=[
            f"VERSION: {APP_VERSION}",
            f"ENV: {cfg.app_env.upper()}",
            f"ACTIVE THEME: {active_theme.upper()}",
            f"CURRENCY: {cfg.currency}",
            f"DB: {db_health['backend'].upper()} (v{db_health['schema_version']})",
        ],
    )

    # 1. AI Configuration & Live Connectivity Test
    render_section_header("01 / AI & GEMINI CONFIGURATION")
    ai_r1_c1, ai_r1_c2 = st.columns([1.5, 1.0], vertical_alignment="bottom")
    with ai_r1_c1:
        api_key_input = st.text_input(
            "Gemini API Key (Session-Only — never persisted to disk or database)",
            value=st.session_state.get("api_key_override", ""),
            type="password",
            help="Leave empty to use GEMINI_API_KEY from environment or Streamlit Secrets.",
        )
    with ai_r1_c2:
        models_list = [
            "gemini-3.5-flash-lite",
            "gemini-3.5-flash",
            "gemini-3.8-flash",
            "gemini-2.5-flash-lite",
            "gemini-2.5-flash",
            "gemini-2.5-pro",
        ]
        if cfg.gemini_model and cfg.gemini_model not in models_list:
            models_list.append(cfg.gemini_model)
        model_choice = st.selectbox(
            "Gemini Model",
            options=models_list,
            index=models_list.index(cfg.gemini_model) if cfg.gemini_model in models_list else 0,
            accept_new_options=True,
        ) or "gemini-3.5-flash-lite"

    gemini_test_result = None
    ai_r2_c1, ai_r2_c2, ai_r2_c3 = st.columns([0.9, 1.7, 1.0], vertical_alignment="bottom")
    with ai_r2_c1:
        timeout_sec = st.number_input("Request Timeout (sec)", min_value=5, max_value=180, value=int(cfg.gemini_timeout_seconds))
    with ai_r2_c2:
        offline_mode = st.checkbox(
            "Enable Offline Demonstration Mode (no external Gemini calls)",
            value=bool(cfg.offline_demo_mode),
        )
    with ai_r2_c3:
        if st.button("TEST GEMINI API", width="stretch", key="set_test_gemini"):
            key_to_test = api_key_input.strip() or get_gemini_api_key()
            if not key_to_test:
                gemini_test_result = (False, "No Gemini API key configured to test.")
            else:
                try:
                    client = GeminiClient(api_key=key_to_test, model_name=model_choice, timeout_seconds=int(timeout_sec))
                    ok, _latency_ms, msg = client.test_connectivity()
                    gemini_test_result = (ok, msg)
                except GeminiClientError as exc:
                    gemini_test_result = (False, str(exc))

    if gemini_test_result is not None:
        if gemini_test_result[0]:
            st.success(gemini_test_result[1])
        else:
            st.error(gemini_test_result[1])

    st.caption(f"Env/Secret GEMINI_API_KEY detected: {'YES' if bool(get_gemini_api_key()) else 'NO'} | Active AI Status: {ai_status}")

    # 2. Appearance & Currency
    render_section_header("02 / APPEARANCE & REPORTING CURRENCY")
    theme_label = "DARK (#101010)" if active_theme == "dark" else "LIGHT (#F3F1EB)"
    st.markdown(
        f"<div class='rp-notice'><strong>ACTIVE THEME:</strong> {theme_label} — "
        f"Switching Light/Dark updates the entire interface immediately and persists across navigation.</div>",
        unsafe_allow_html=True,
    )
    a1, a2 = st.columns([1.0, 1.4], vertical_alignment="bottom")
    with a1:
        theme_choice = st.radio(
            "Editorial Theme",
            options=["light", "dark"],
            index=0 if active_theme == "light" else 1,
            horizontal=True,
            key="settings_theme_radio",
        )
        if theme_choice != active_theme:
            set_active_theme(theme_choice)
            st.rerun()
    with a2:
        curr_codes = list(SUPPORTED_CURRENCIES.keys())
        curr_choice = st.selectbox(
            "Reporting Currency (Presentation Formatting Only — No Auto FX)",
            options=curr_codes,
            format_func=lambda c: f"{c} — {SUPPORTED_CURRENCIES[c]['name']}",
            index=curr_codes.index(cfg.currency) if cfg.currency in curr_codes else 0,
        )

    # 3. Data Validation
    render_section_header("03 / DATA VALIDATION SETTINGS")
    v1, v2 = st.columns([1.0, 1.8], vertical_alignment="bottom")
    with v1:
        stale_hours = st.number_input(
            "Stale Source Freshness Threshold (hours)",
            min_value=1,
            max_value=720,
            value=int(cfg.stale_threshold_hours),
        )
    with v2:
        strict_totals = st.checkbox(
            "Enforce strict line-item total validation (quantity × unit price − discount)",
            value=bool(cfg.strict_total_validation),
        )

    # 4. Email (SMTP) & Connection Test
    render_section_header("04 / EMAIL DELIVERY (SMTP / GMAIL)")
    smtp_state, smtp_msg = get_email_configuration_status(
        cfg.smtp_host, cfg.smtp_port, cfg.smtp_username, smtp_pass_active, cfg.default_recipient_email
    )
    st.caption(f"Current SMTP Status: {smtp_state} — {smtp_msg}")
    s1, s2, s3 = st.columns([1.4, 0.9, 0.9], vertical_alignment="bottom")
    smtp_host = s1.text_input("SMTP Host", value=cfg.smtp_host)
    smtp_port = s2.number_input("SMTP Port", min_value=1, max_value=65535, value=int(cfg.smtp_port))
    smtp_tls = s3.checkbox("Use STARTTLS", value=bool(cfg.smtp_use_tls))

    s4, s5, s6, s7 = st.columns(4, vertical_alignment="bottom")
    smtp_user = s4.text_input("SMTP Username", value=cfg.smtp_username)
    smtp_sender = s5.text_input("Sender Email (optional)", value=cfg.smtp_sender_email)
    smtp_pass = s6.text_input("SMTP Password (Session)", value=st.session_state.get("smtp_password_override", ""), type="password")
    recip = s7.text_input("Default Recipient Email", value=cfg.default_recipient_email)
    if st.button("TEST SMTP CONNECTION", key="set_test_smtp"):
        ok, msg = test_smtp_connection(smtp_host, int(smtp_port), smtp_user, smtp_pass or get_smtp_password(), smtp_tls)
        if ok:
            st.success(msg)
        else:
            st.error(msg)

    # 5. Google Sheets & Connection Test
    render_section_header("05 / GOOGLE SHEETS CONNECTOR")
    cloud_sa_present = bool(get_google_service_account_dict())
    st.caption(f"Cloud/Secrets Service Account Detected: {'YES' if cloud_sa_present else 'NO'}")
    gs_sa = st.text_input("Local Service Account JSON Path (leave empty if using Streamlit Secrets)", value=cfg.google_service_account_json)
    g1, g2 = st.columns([1.6, 1.0], vertical_alignment="bottom")
    gs_sales = g1.text_input("Sales Sheet URL / ID", value=cfg.gsheet_sales_url)
    gs_sales_ws = g2.text_input("Sales Worksheet Name", value=cfg.gsheet_sales_worksheet)
    g3, g4 = st.columns([1.6, 1.0], vertical_alignment="bottom")
    gs_inv = g3.text_input("Inventory Sheet URL / ID", value=cfg.gsheet_inventory_url)
    gs_inv_ws = g4.text_input("Inventory Worksheet Name", value=cfg.gsheet_inventory_worksheet)
    g5, g6 = st.columns([1.6, 1.0], vertical_alignment="bottom")
    gs_staff = g5.text_input("Staffing Sheet URL / ID", value=cfg.gsheet_staffing_url)
    gs_staff_ws = g6.text_input("Staffing Worksheet Name", value=cfg.gsheet_staffing_worksheet)
    g7, g8 = st.columns([1.6, 1.0], vertical_alignment="bottom")
    gs_fb = g7.text_input("Feedback Sheet URL / ID", value=cfg.gsheet_feedback_url)
    gs_fb_ws = g8.text_input("Feedback Worksheet Name", value=cfg.gsheet_feedback_worksheet)

    gs_btn_c1, gs_btn_c2 = st.columns(2, vertical_alignment="bottom")
    with gs_btn_c1:
        if st.button("TEST GOOGLE SHEETS CONNECTION", width="stretch", key="set_test_gs"):
            test_url = gs_sales or gs_inv or gs_staff or gs_fb
            test_ws = gs_sales_ws if gs_sales else (gs_inv_ws if gs_inv else (gs_staff_ws if gs_staff else gs_fb_ws))
            if not test_url:
                st.warning("Enter at least one Google Sheet URL/ID to test connectivity.")
            else:
                ok, _rows, cols, msg = test_gsheet_connection(test_url, gs_sa, test_ws)
                if ok:
                    st.success(f"{msg} Columns: {', '.join(cols)}")
                else:
                    st.error(msg)
    with gs_btn_c2:
        if st.button("SAVE ALL SETTINGS", type="primary", width="stretch", key="set_save_all"):
            st.session_state["api_key_override"] = api_key_input.strip()
            st.session_state["smtp_password_override"] = smtp_pass
            set_active_theme(theme_choice)
            cfg.currency = curr_choice
            cfg.gemini_model = model_choice
            cfg.gemini_timeout_seconds = int(timeout_sec)
            cfg.offline_demo_mode = bool(offline_mode)
            cfg.stale_threshold_hours = int(stale_hours)
            cfg.strict_total_validation = bool(strict_totals)
            cfg.smtp_host = smtp_host.strip()
            cfg.smtp_port = int(smtp_port)
            cfg.smtp_use_tls = bool(smtp_tls)
            cfg.smtp_username = smtp_user.strip()
            cfg.smtp_sender_email = smtp_sender.strip()
            cfg.default_recipient_email = recip.strip()
            cfg.google_service_account_json = gs_sa.strip()
            cfg.gsheet_sales_url = gs_sales.strip()
            cfg.gsheet_sales_worksheet = gs_sales_ws.strip() or "sales"
            cfg.gsheet_inventory_url = gs_inv.strip()
            cfg.gsheet_inventory_worksheet = gs_inv_ws.strip() or "inventory"
            cfg.gsheet_staffing_url = gs_staff.strip()
            cfg.gsheet_staffing_worksheet = gs_staff_ws.strip() or "staffing"
            cfg.gsheet_feedback_url = gs_fb.strip()
            cfg.gsheet_feedback_worksheet = gs_fb_ws.strip() or "feedback"
            save_settings(cfg)
            recompute_analytics_only()
            st.success("All settings saved and applied.")
            st.rerun()

    # 6. System Health
    render_section_header("06 / SYSTEM HEALTH & PERSISTENCE")
    render_kpi_strip([
        ("APP VERSION", APP_VERSION, f"Env: {cfg.app_env.upper()} | Theme: {active_theme.upper()}"),
        ("DATABASE", f"{db_health['backend']} ({db_health['status']})", f"Schema v{db_health['schema_version']}"),
        ("SCHEDULER", "ACTIVE" if cfg.scheduler_enabled and sched_status["job_scheduled"] else "STANDBY", f"Next: {sched_status['next_run_time'] or 'None'}"),
        ("LAST GOOD WORKFLOW", last_ok_wf["run_id"] if last_ok_wf else "NONE", last_ok_wf["started_at"] if last_ok_wf else "Not yet run"),
    ])
    tbl_rows = [{"Database Table": k, "Row Count": v} for k, v in db_health["table_counts"].items()]
    render_table(pd.DataFrame(tbl_rows))

    # 7. User Management & RBAC (Admin Only)
    render_section_header("07 / USER MANAGEMENT & PASSWORD CONTROLS")
    if user and not user.get("is_demo_session"):
        users_list = list_users(user)
        if users_list:
            render_table(pd.DataFrame(users_list))

        u_c1, u_c2 = st.columns(2)
        with u_c1:
            with st.form("create_user_form"):
                st.markdown("**CREATE NEW USER**")
                nu_name = st.text_input("Username (min 3 chars)")
                nu_full = st.text_input("Full Name")
                nu_role = st.selectbox("Role", options=list(VALID_ROLES), index=1)
                nu_pw = st.text_input("Password (min 8 chars)", type="password")
                if st.form_submit_button("CREATE USER", type="primary", width="stretch"):
                    try:
                        create_user(nu_name, nu_full, nu_role, nu_pw, actor_user=user)
                        st.success(f"User '{nu_name.strip().lower()}' created.")
                        st.rerun()
                    except (ValueError, PermissionError) as exc:
                        st.error(str(exc))

        with u_c2:
            if users_list:
                with st.form("manage_user_form"):
                    st.markdown("**UPDATE ROLE / RESET PASSWORD**")
                    target_u = st.selectbox("Target User", options=[u["username"] for u in users_list])
                    new_role = st.selectbox("Role", options=list(VALID_ROLES), key="upd_role_sel")
                    new_active = st.checkbox("Account Active", value=True)
                    reset_pw = st.text_input("New Password (optional reset, min 8 chars)", type="password")
                    if st.form_submit_button("APPLY USER UPDATE", width="stretch"):
                        try:
                            set_user_active_and_role(target_u, new_role, new_active, actor_user=user)
                            if reset_pw:
                                change_password(target_u, reset_pw, actor_user=user)
                            st.success(f"Updated '{target_u}'.")
                            st.rerun()
                        except (ValueError, PermissionError) as exc:
                            st.error(str(exc))
    else:
        st.info("Sign in with an authenticated Admin database account (not a Demo Persona) to manage persistent users.")
