"""Shared Streamlit session-state orchestration helpers for RETAILPULSE AI."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Dict, Optional

import streamlit as st

from config.settings import AppSettings, load_settings, save_settings
from core.analytics import build_analytics_bundle
from core.auth import (
    bootstrap_initial_admin,
    has_permission,
    is_session_expired,
    require_permission,
)
from core.data_loader import generate_demo_datasets, load_csv_from_path
from core.database import get_latest_valid_kpi_before, init_db
from core.scheduler import SourceInput, execute_daily_workflow
from core.validator import (
    ValidationResult,
    validate_feedback,
    validate_inventory,
    validate_sales,
    validate_staffing,
)


def ensure_app_settings() -> AppSettings:
    """Initialize settings and theme in session state without touching the database."""
    if "app_settings" not in st.session_state:
        st.session_state["app_settings"] = load_settings()
    cfg: AppSettings = st.session_state["app_settings"]
    if "theme" not in st.session_state:
        st.session_state["theme"] = "dark" if str(cfg.theme).lower() == "dark" else "light"
    return cfg


def init_session_state() -> None:
    """Initialize required session keys on first page load (post startup-validation)."""
    ensure_app_settings()
    init_db()
    bootstrap_initial_admin()
    if "auth_user" not in st.session_state:
        st.session_state["auth_user"] = None
    else:
        cfg_cur: AppSettings = st.session_state["app_settings"]
        if st.session_state["auth_user"] is not None and is_session_expired(
            st.session_state["auth_user"], ttl_minutes=cfg_cur.session_ttl_minutes
        ):
            st.session_state["auth_user"] = None
    if "api_key_override" not in st.session_state:
        st.session_state["api_key_override"] = ""
    if "smtp_password_override" not in st.session_state:
        st.session_state["smtp_password_override"] = ""
    if "reporting_date" not in st.session_state:
        st.session_state["reporting_date"] = date.today().isoformat()
    if "period_start_date" not in st.session_state:
        st.session_state["period_start_date"] = (date.today() - timedelta(days=6)).isoformat()
    if "raw_sources" not in st.session_state:
        st.session_state["raw_sources"] = {
            "sales": SourceInput(),
            "inventory": SourceInput(),
            "staffing": SourceInput(),
            "feedback": SourceInput(),
        }
    if "validations" not in st.session_state:
        st.session_state["validations"] = {}
    if "analytics_bundle" not in st.session_state:
        st.session_state["analytics_bundle"] = None
    if "ai_brief" not in st.session_state:
        st.session_state["ai_brief"] = None
    if "latest_report_id" not in st.session_state:
        st.session_state["latest_report_id"] = None
    if "last_workflow_log" not in st.session_state:
        st.session_state["last_workflow_log"] = None
    if "expected_shift_minimums" not in st.session_state:
        st.session_state["expected_shift_minimums"] = {}
    if "demo_loaded" not in st.session_state:
        cfg_init: AppSettings = st.session_state["app_settings"]
        if not cfg_init.is_production and cfg_init.offline_demo_mode:
            load_demo_into_session(run_workflow=False)
        else:
            st.session_state["demo_loaded"] = False
            recompute_analytics_only()


def get_current_user() -> Optional[dict]:
    """Return active authenticated user session or local non-auth fallback if disabled."""
    cfg: AppSettings = st.session_state["app_settings"]
    user = st.session_state.get("auth_user")
    if user is not None:
        return user
    if not cfg.auth_required and not cfg.is_production:
        return {
            "id": 0,
            "username": "local_operator",
            "full_name": "Local Operator",
            "role": "Admin",
            "is_active": True,
            "is_demo_session": True,
        }
    return None


def check_user_permission(permission: str) -> bool:
    """Return True if current user session holds `permission`."""
    return has_permission(get_current_user(), permission)


def set_active_theme(new_theme: str) -> None:
    """Persist and immediately apply theme across session state and saved settings."""
    normalized = "dark" if str(new_theme).lower() == "dark" else "light"
    st.session_state["theme"] = normalized
    cfg: AppSettings = st.session_state["app_settings"]
    if cfg.theme != normalized:
        cfg.theme = normalized
        save_settings(cfg)


def get_active_theme() -> str:
    """Return the active theme from session state."""
    return "dark" if str(st.session_state.get("theme", "light")).lower() == "dark" else "light"


def recompute_analytics_only() -> None:
    """Re-validate raw_sources and update AnalyticsBundle without altering theme."""
    cfg: AppSettings = st.session_state["app_settings"]
    rep_date: str = st.session_state["reporting_date"]
    period_start: Optional[str] = st.session_state.get("period_start_date")
    raw_sources: Dict[str, SourceInput] = st.session_state["raw_sources"]

    vals: Dict[str, ValidationResult] = {}
    s_src = raw_sources.get("sales") or SourceInput()
    vals["sales"] = validate_sales(
        df=s_src.df,
        file_name=s_src.file_name,
        source_timestamp=s_src.source_timestamp,
        reporting_date=rep_date,
        upload_date=s_src.upload_date,
        stale_threshold_hours=cfg.stale_threshold_hours,
        processing_failed_error=s_src.processing_error,
        is_empty_file=s_src.is_empty_file,
        strict_total_check=cfg.strict_total_validation,
    )
    for sname, vfn in [
        ("inventory", validate_inventory),
        ("staffing", validate_staffing),
        ("feedback", validate_feedback),
    ]:
        src = raw_sources.get(sname) or SourceInput()
        vals[sname] = vfn(
            df=src.df,
            file_name=src.file_name,
            source_timestamp=src.source_timestamp,
            reporting_date=rep_date,
            upload_date=src.upload_date,
            stale_threshold_hours=cfg.stale_threshold_hours,
            processing_failed_error=src.processing_error,
            is_empty_file=src.is_empty_file,
        )

    prev = get_latest_valid_kpi_before(rep_date)
    shift_mins = st.session_state.get("expected_shift_minimums") or None
    bundle = build_analytics_bundle(
        validations=vals,
        reporting_date=rep_date,
        currency=cfg.currency,
        period_start_date=period_start,
        previous_snapshot=prev,
        expected_shift_minimums=shift_mins,
    )
    st.session_state["validations"] = vals
    st.session_state["analytics_bundle"] = bundle


def load_demo_into_session(
    missing_source: Optional[str] = None,
    run_workflow: bool = False,
) -> None:
    """Generate/load 7-day INR-denominated synthetic demo CSVs while preserving theme."""
    rep_date = date.today().isoformat()
    st.session_state["reporting_date"] = rep_date
    st.session_state["period_start_date"] = (date.today() - timedelta(days=6)).isoformat()
    paths = generate_demo_datasets(end_date=date.today())

    raw_sources: Dict[str, SourceInput] = {}
    for name in ["sales", "inventory", "staffing", "feedback"]:
        if missing_source == name:
            raw_sources[name] = SourceInput()
            continue
        p = paths[name]
        df, is_empty, err = load_csv_from_path(p)
        ts = datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
        raw_sources[name] = SourceInput(
            df=df,
            file_name=p.name,
            source_timestamp=ts,
            upload_date=ts,
            is_empty_file=is_empty,
            processing_error=err,
        )

    st.session_state["raw_sources"] = raw_sources
    st.session_state["demo_loaded"] = True
    st.session_state["ai_brief"] = None
    st.session_state["latest_report_id"] = None

    if run_workflow:
        run_full_workflow_in_session()
    else:
        recompute_analytics_only()


def reset_demo_session() -> None:
    """Clear all loaded datasets and metrics back to empty Missing state."""
    st.session_state["raw_sources"] = {
        "sales": SourceInput(),
        "inventory": SourceInput(),
        "staffing": SourceInput(),
        "feedback": SourceInput(),
    }
    st.session_state["demo_loaded"] = False
    st.session_state["ai_brief"] = None
    st.session_state["latest_report_id"] = None
    recompute_analytics_only()


def run_full_workflow_in_session(
    trigger_type: str = "manual",
    enable_ai_feedback: bool = False,
) -> None:
    """Execute the 15-step workflow against current session sources (RBAC guarded)."""
    require_permission(get_current_user(), "generate_reports")
    cfg: AppSettings = st.session_state["app_settings"]
    rep_date: str = st.session_state["reporting_date"]
    period_start: Optional[str] = st.session_state.get("period_start_date")
    raw_sources: Dict[str, SourceInput] = st.session_state["raw_sources"]
    shift_mins = st.session_state.get("expected_shift_minimums") or None

    log, bundle, brief, vals, report_id = execute_daily_workflow(
        sources_input=raw_sources,
        reporting_date=rep_date,
        period_start_date=period_start,
        trigger_type=trigger_type,
        settings=cfg,
        api_key_override=st.session_state.get("api_key_override", ""),
        expected_shift_minimums=shift_mins,
        enable_ai_feedback_classification=enable_ai_feedback,
    )
    st.session_state["last_workflow_log"] = log
    st.session_state["validations"] = vals
    st.session_state["analytics_bundle"] = bundle
    st.session_state["ai_brief"] = brief
    st.session_state["latest_report_id"] = report_id
