"""08 — Workflow Automation, APScheduler & Email Delivery page for RETAILPULSE AI."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from config.settings import N8N_WORKFLOW_PATH, get_smtp_password, save_settings
from core.database import (
    list_audit_events,
    list_daily_reports,
    list_email_delivery_history,
    list_workflow_executions,
)
from core.emailer import get_email_configuration_status, send_approved_report_email
from core.scheduler import get_scheduler_manager
from modules.state_helpers import (
    check_user_permission,
    get_current_user,
    run_full_workflow_in_session,
)
from modules.styles import render_masthead, render_section_header, render_table


def render_automation() -> None:
    if not check_user_permission("manage_automation"):
        st.error("Access Denied: Admin role is required to manage automation schedules and triggers.")
        return

    cfg = st.session_state["app_settings"]
    user = get_current_user() or {"username": "admin", "role": "Admin"}
    sched_mgr = get_scheduler_manager()
    sched_status = sched_mgr.get_status()
    exec_logs = list_workflow_executions(limit=25)
    last_exec = exec_logs[0] if exec_logs else None
    last_ok = next((r for r in exec_logs if r["status"] in {"SUCCESS", "PARTIAL"}), None)
    last_fail = next((r for r in exec_logs if r["status"] == "FAILED"), None)

    render_masthead(
        kicker="08 / ORCHESTRATION, SCHEDULING & DELIVERY",
        title="AUTOMATION ENGINE",
        meta_items=[
            f"SCHEDULER: {'ACTIVE' if cfg.scheduler_enabled and sched_status['job_scheduled'] else 'DISABLED'}",
            f"TIME: {cfg.scheduler_hour:02d}:{cfg.scheduler_minute:02d} DAILY",
            f"NEXT RUN: {sched_status['next_run_time'] or 'NOT SCHEDULED'}",
            f"PREVIOUS RUN: {last_exec['started_at'] + ' (' + last_exec['trigger_type'].upper() + ': ' + last_exec['status'] + ')' if last_exec else 'NONE'}",
        ],
    )

    st.markdown(
        "<div class='rp-notice'><strong>SCHEDULER ARCHITECTURE:</strong> "
        "APScheduler executes in-process while the app service is running; for headless execution independent of browser tabs, "
        "run <code>python run_scheduler.py</code>. Duplicate scheduled runs on the same reporting date are automatically prevented.</div>",
        unsafe_allow_html=True,
    )

    render_section_header("DAILY WORKFLOW EXECUTION & SCHEDULING")
    if st.button("RUN 15-STEP WORKFLOW NOW (MANUAL)", type="primary", width="stretch", key="auto_run_btn"):
        with st.spinner("Executing full 15-step workflow..."):
            run_full_workflow_in_session(trigger_type="manual")
        st.rerun()

    s_c1, s_c2, s_c3, s_c4, s_c5 = st.columns([0.9, 0.9, 1.1, 1.3, 1.1], vertical_alignment="bottom")
    with s_c1:
        new_hour = st.number_input("Hour (0–23)", min_value=0, max_value=23, value=int(cfg.scheduler_hour))
    with s_c2:
        new_min = st.number_input("Minute (0–59)", min_value=0, max_value=59, value=int(cfg.scheduler_minute))
    with s_c3:
        tz_opts = ["Asia/Kolkata", "UTC", "America/New_York", "Europe/London", "Asia/Singapore"]
        if cfg.scheduler_timezone not in tz_opts:
            tz_opts.append(cfg.scheduler_timezone)
        new_tz = st.selectbox("Timezone", options=tz_opts, index=tz_opts.index(cfg.scheduler_timezone))
    with s_c4:
        enable_toggle = st.checkbox("Enable Daily Schedule", value=bool(cfg.scheduler_enabled))
    with s_c5:
        if st.button("SAVE & APPLY", width="stretch", key="auto_save_sched"):
            cfg.scheduler_hour = int(new_hour)
            cfg.scheduler_minute = int(new_min)
            cfg.scheduler_timezone = new_tz
            cfg.scheduler_enabled = bool(enable_toggle)
            save_settings(cfg)
            sched_mgr.configure_schedule(
                cfg.scheduler_enabled,
                cfg.scheduler_hour,
                cfg.scheduler_minute,
                timezone_name=cfg.scheduler_timezone,
            )
            st.success("Schedule configuration saved and applied.")
            st.rerun()

    last_wf = st.session_state.get("last_workflow_log")
    if last_wf:
        render_section_header(f"LATEST RUN TRACE — {last_wf.run_id} ({last_wf.trigger_type.upper()} / {last_wf.status})")
        for step in last_wf.steps_completed:
            st.markdown(f"- `{step}`")
        if last_wf.error_message:
            st.error(last_wf.error_message)

    render_section_header("STEP 15 / APPROVED REPORT EMAIL DELIVERY")
    smtp_pass = get_smtp_password(st.session_state.get("smtp_password_override", ""))
    smtp_state, smtp_msg = get_email_configuration_status(
        cfg.smtp_host, cfg.smtp_port, cfg.smtp_username, smtp_pass, cfg.default_recipient_email
    )
    st.markdown(f"**SMTP STATUS:** `{smtp_state}` — {smtp_msg}")

    reports = list_daily_reports(limit=20)
    approved_reports = [r for r in reports if r["approval_status"] == "APPROVED"]
    if not reports:
        st.info("No generated reports available yet. Run the workflow first.")
    elif not approved_reports:
        st.warning("No reports currently have APPROVED status. Approve a report in 06 — Daily Intelligence before sending.")
    else:
        rep_opts = {
            f"{r['report_id']} ({r['reporting_date']}) — {r['approval_status']}": r["report_id"]
            for r in approved_reports
        }
        sel_rep = st.selectbox("SELECT APPROVED REPORT", options=list(rep_opts.keys()))
        c_em1, c_em2, c_em3 = st.columns([2.0, 1.0, 1.0], vertical_alignment="bottom")
        recipient = c_em1.text_input("RECIPIENT EMAIL", value=cfg.default_recipient_email)
        attach_html = c_em2.checkbox("Attach HTML Report", value=True)
        confirm_send = c_em3.checkbox("Confirm Email Send", value=False)
        if st.button("SEND APPROVED REPORT VIA SMTP", type="primary", width="stretch", disabled=not confirm_send, key="auto_send_email"):
            ok, msg = send_approved_report_email(
                report_id=rep_opts[sel_rep],
                recipient_email=recipient,
                smtp_host=cfg.smtp_host,
                smtp_port=cfg.smtp_port,
                smtp_username=cfg.smtp_username,
                smtp_password=smtp_pass,
                use_tls=cfg.smtp_use_tls,
                sender_email=cfg.smtp_sender_email,
                attach_html=attach_html,
                actor_username=user["username"],
                actor_role=user["role"],
            )
            if ok:
                st.success(msg)
            else:
                st.error(msg)

    email_hist = list_email_delivery_history(limit=15)
    if email_hist:
        with st.expander("EMAIL DELIVERY HISTORY"):
            render_table(pd.DataFrame(email_hist))

    render_section_header("OPTIONAL n8n WORKFLOW EXPORT")
    st.caption(
        "Exportable n8n workflow JSON representing the 15-step workflow. "
        "External n8n execution requires importing this JSON into your n8n server and configuring Google Sheets/Gemini/SMTP credentials."
    )
    if N8N_WORKFLOW_PATH.exists():
        st.download_button(
            "DOWNLOAD n8n WORKFLOW (.JSON)",
            data=N8N_WORKFLOW_PATH.read_bytes(),
            file_name="retailpulse_n8n_workflow.json",
            mime="application/json",
        )

    render_section_header("WORKFLOW EXECUTION & FAILURE HISTORY")
    if exec_logs:
        df_exec = pd.DataFrame(exec_logs)[["run_id", "started_at", "finished_at", "trigger_type", "reporting_date", "status", "report_id", "error_message"]]
        render_table(df_exec)
        if last_ok:
            st.caption(f"Last successful run: {last_ok['run_id']} at {last_ok['started_at']}")
        if last_fail:
            st.caption(f"Last failure: {last_fail['run_id']} — {last_fail['error_message']}")
    else:
        st.info("No workflow executions logged yet.")

    with st.expander("SYSTEM AUDIT TRAIL (RECENT EVENTS)"):
        audits = list_audit_events(limit=30)
        if audits:
            render_table(pd.DataFrame(audits)[["timestamp", "event_type", "component", "status", "message"]])
