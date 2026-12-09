"""Centralized configuration and secrets management for RETAILPULSE AI.

Supports local `.env` files, environment variables, and Streamlit Cloud
`st.secrets` without ever writing secrets to SQLite, logs, or runtime JSON.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from dotenv import load_dotenv
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DEMO_DATA_DIR = DATA_DIR / "demo"
DATABASE_PATH = BASE_DIR / "database" / "retailpulse.db"
REPORTS_GENERATED_DIR = BASE_DIR / "reports" / "generated"
REPORTS_SAMPLES_DIR = BASE_DIR / "reports" / "samples"
TEMPLATES_DIR = BASE_DIR / "reports" / "templates"
PROMPT_PATH = BASE_DIR / "prompts" / "retail_analyst_system_prompt.txt"
RUNTIME_SETTINGS_PATH = BASE_DIR / "config" / "runtime_settings.json"
N8N_WORKFLOW_PATH = BASE_DIR / "workflow" / "retailpulse_n8n_workflow.json"

APP_VERSION = "2.1.0"

load_dotenv(BASE_DIR / ".env")


def get_config_value(key: str, default: str = "") -> str:
    """Resolve configuration value from environment first, then Streamlit secrets."""
    env_val = os.getenv(key)
    if env_val is not None and str(env_val).strip() != "":
        return str(env_val).strip()
    try:
        import streamlit as st

        if key in st.secrets:
            sec_val = st.secrets[key]
            if sec_val is not None and str(sec_val).strip() != "":
                return str(sec_val).strip()
    except Exception:
        pass
    return default


def get_google_service_account_dict() -> Optional[Dict[str, Any]]:
    """Resolve Google service account credentials from env JSON string or st.secrets."""
    json_str = get_config_value("GOOGLE_SERVICE_ACCOUNT_JSON_CONTENT", "")
    if json_str:
        try:
            parsed = json.loads(json_str)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            return None

    try:
        import streamlit as st

        if "gcp_service_account" in st.secrets:
            sec_obj = dict(st.secrets["gcp_service_account"])
            if sec_obj:
                return sec_obj
    except Exception:
        pass
    return None


class AppSettings(BaseModel):
    """Typed non-secret runtime settings for RETAILPULSE AI."""

    app_version: str = Field(default=APP_VERSION)
    app_env: str = Field(default="local")  # local | production
    auth_required: bool = Field(default=True)
    session_ttl_minutes: int = Field(default=480, ge=5, le=10080)
    currency: str = Field(default="INR")
    gemini_model: str = Field(default="gemini-3.5-flash-lite")
    gemini_timeout_seconds: int = Field(default=30, ge=5, le=180)
    offline_demo_mode: bool = Field(default=True)
    theme: str = Field(default="light")
    stale_threshold_hours: int = Field(default=36, ge=1, le=720)
    strict_total_validation: bool = Field(default=True)
    max_upload_mb: int = Field(default=25, ge=1, le=200)
    scheduler_enabled: bool = Field(default=False)
    scheduler_hour: int = Field(default=21, ge=0, le=23)
    scheduler_minute: int = Field(default=0, ge=0, le=59)
    scheduler_timezone: str = Field(default="Asia/Kolkata")

    # Non-secret email settings
    smtp_host: str = Field(default="smtp.gmail.com")
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str = Field(default="")
    smtp_sender_email: str = Field(default="")
    smtp_use_tls: bool = Field(default=True)
    default_recipient_email: str = Field(default="")

    # Non-secret Google Sheets settings
    google_service_account_json: str = Field(default="")
    gsheet_sales_url: str = Field(default="")
    gsheet_sales_worksheet: str = Field(default="sales")
    gsheet_inventory_url: str = Field(default="")
    gsheet_inventory_worksheet: str = Field(default="inventory")
    gsheet_staffing_url: str = Field(default="")
    gsheet_staffing_worksheet: str = Field(default="staffing")
    gsheet_feedback_url: str = Field(default="")
    gsheet_feedback_worksheet: str = Field(default="feedback")

    @property
    def is_production(self) -> bool:
        return self.app_env.strip().lower() == "production"


def _cfg_bool(key: str, default: bool) -> bool:
    val = get_config_value(key, "")
    if not val:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


def _cfg_int(key: str, default: int) -> int:
    val = get_config_value(key, "")
    if not val:
        return default
    try:
        return int(val.strip())
    except ValueError:
        return default


def load_settings() -> AppSettings:
    """Load settings from env / Streamlit secrets, overlaid with non-secret runtime JSON."""
    app_env = get_config_value("APP_ENV", "local").lower()
    if app_env not in {"local", "production"}:
        app_env = "local"

    base = AppSettings(
        app_env=app_env,
        auth_required=True if app_env == "production" else _cfg_bool("AUTH_REQUIRED", True),
        session_ttl_minutes=_cfg_int("SESSION_TTL_MINUTES", 480),
        currency=get_config_value("REPORTING_CURRENCY", "INR").upper(),
        gemini_model=get_config_value("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        gemini_timeout_seconds=_cfg_int("GEMINI_TIMEOUT_SECONDS", 30),
        offline_demo_mode=_cfg_bool("OFFLINE_DEMO_MODE", app_env != "production"),
        theme=get_config_value("DEFAULT_THEME", "light"),
        stale_threshold_hours=_cfg_int("STALE_THRESHOLD_HOURS", 36),
        strict_total_validation=_cfg_bool("STRICT_TOTAL_VALIDATION", True),
        max_upload_mb=_cfg_int("MAX_UPLOAD_MB", 25),
        scheduler_enabled=_cfg_bool("SCHEDULER_ENABLED", False),
        scheduler_hour=_cfg_int("SCHEDULER_HOUR", 21),
        scheduler_minute=_cfg_int("SCHEDULER_MINUTE", 0),
        scheduler_timezone=get_config_value("SCHEDULER_TIMEZONE", "Asia/Kolkata"),
        smtp_host=get_config_value("SMTP_HOST", "smtp.gmail.com"),
        smtp_port=_cfg_int("SMTP_PORT", 587),
        smtp_username=get_config_value("SMTP_USERNAME", ""),
        smtp_sender_email=get_config_value("SMTP_SENDER_EMAIL", ""),
        smtp_use_tls=_cfg_bool("SMTP_USE_TLS", True),
        default_recipient_email=get_config_value("DEFAULT_RECIPIENT_EMAIL", ""),
        google_service_account_json=get_config_value("GOOGLE_SERVICE_ACCOUNT_JSON", ""),
        gsheet_sales_url=get_config_value("GSHEET_SALES_URL", ""),
        gsheet_sales_worksheet=get_config_value("GSHEET_SALES_WORKSHEET", "sales"),
        gsheet_inventory_url=get_config_value("GSHEET_INVENTORY_URL", ""),
        gsheet_inventory_worksheet=get_config_value("GSHEET_INVENTORY_WORKSHEET", "inventory"),
        gsheet_staffing_url=get_config_value("GSHEET_STAFFING_URL", ""),
        gsheet_staffing_worksheet=get_config_value("GSHEET_STAFFING_WORKSHEET", "staffing"),
        gsheet_feedback_url=get_config_value("GSHEET_FEEDBACK_URL", ""),
        gsheet_feedback_worksheet=get_config_value("GSHEET_FEEDBACK_WORKSHEET", "feedback"),
    )
    if RUNTIME_SETTINGS_PATH.exists():
        try:
            raw = json.loads(RUNTIME_SETTINGS_PATH.read_text(encoding="utf-8"))
            merged = base.model_dump()
            # Never allow runtime JSON to override production security flags
            protected = (
                {"app_env", "auth_required", "offline_demo_mode", "app_version"}
                if app_env == "production"
                else {"app_version"}
            )
            merged.update(
                {k: v for k, v in raw.items() if k in merged and k not in protected and v is not None}
            )
            return AppSettings(**merged)
        except (OSError, json.JSONDecodeError, ValueError):
            return base
    return base


def save_settings(settings: AppSettings) -> None:
    """Persist non-secret runtime settings to disk (local dev convenience)."""
    try:
        RUNTIME_SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        RUNTIME_SETTINGS_PATH.write_text(
            json.dumps(settings.model_dump(), indent=2),
            encoding="utf-8",
        )
    except OSError:
        # Ephemeral/read-only cloud filesystems should not crash settings updates
        pass


def get_database_url() -> str:
    """Return configured PostgreSQL DATABASE_URL or empty string for local SQLite."""
    return get_config_value("DATABASE_URL", "")


def get_gemini_api_key(override_key: Optional[str] = None) -> str:
    """Resolve Gemini API key from session override, env, or Streamlit secrets."""
    if override_key and override_key.strip():
        return override_key.strip()
    return get_config_value("GEMINI_API_KEY", "")


def get_smtp_password(override_password: Optional[str] = None) -> str:
    """Resolve SMTP password from session override, env, or Streamlit secrets."""
    if override_password and override_password.strip():
        return override_password.strip()
    return get_config_value("SMTP_PASSWORD", "")


def get_admin_bootstrap_config() -> Tuple[str, str]:
    """Return (admin_username, admin_initial_password) from env/secrets (never hardcoded)."""
    username = get_config_value("ADMIN_USERNAME", "admin")
    password = get_config_value("ADMIN_INITIAL_PASSWORD", "")
    return username, password


def _redact_connection_error(message: str) -> str:
    """Scrub credentials or DSN userinfo from database connection errors."""
    scrubbed = re.sub(r"://[^/\s@]+@", "://[REDACTED]@", str(message))
    return re.sub(r"password=[^\s&'\"]+", "password=[REDACTED]", scrubbed, flags=re.IGNORECASE)


def validate_production_startup(
    settings: Optional[AppSettings] = None,
    check_db_connectivity: bool = True,
    verify_admin_bootstrap: bool = True,
) -> Tuple[bool, List[str]]:
    """Fail-closed validation of production config, PostgreSQL, and admin provisioning.

    Runs strictly before any database initialization or SQLite fallback.
    """
    cfg = settings or load_settings()
    if not cfg.is_production:
        return True, []

    issues: List[str] = []
    if not cfg.auth_required:
        issues.append("Production mode requires `AUTH_REQUIRED=true`.")

    db_url = get_database_url()
    valid_dsn = False
    if not db_url or not db_url.startswith(("postgres://", "postgresql://")):
        issues.append(
            "Production mode (`APP_ENV=production`) requires a PostgreSQL `DATABASE_URL` "
            "(ephemeral SQLite is not permitted for production persistence)."
        )
    else:
        parsed = urlparse(db_url)
        if not parsed.hostname:
            issues.append(
                "Invalid PostgreSQL `DATABASE_URL` format: hostname is missing."
            )
        else:
            valid_dsn = True

    if valid_dsn and check_db_connectivity:
        try:
            import psycopg

            with psycopg.connect(db_url, connect_timeout=5) as conn:
                conn.execute("SELECT 1")
                if verify_admin_bootstrap:
                    reg = conn.execute("SELECT to_regclass('public.users')").fetchone()
                    has_active_admin = False
                    if reg and reg[0] is not None:
                        adm_row = conn.execute(
                            "SELECT COUNT(*) FROM users WHERE role = 'Admin' AND is_active = 1"
                        ).fetchone()
                        has_active_admin = bool(adm_row and int(adm_row[0]) > 0)
                    if not has_active_admin:
                        _adm_user, adm_pw = get_admin_bootstrap_config()
                        if not adm_pw or len(adm_pw) < 8:
                            issues.append(
                                "Production mode requires either an existing active Admin account or "
                                "`ADMIN_INITIAL_PASSWORD` (>= 8 chars) configured for initial provisioning."
                            )
        except Exception as exc:
            issues.append(
                f"Production PostgreSQL connection check failed ({type(exc).__name__}): "
                f"{_redact_connection_error(str(exc))}"
            )

    return len(issues) == 0, issues


def load_system_prompt() -> str:
    """Read the analyst system prompt from prompts/retail_analyst_system_prompt.txt."""
    if PROMPT_PATH.exists():
        return PROMPT_PATH.read_text(encoding="utf-8").strip()
    raise FileNotFoundError(f"System prompt file not found: {PROMPT_PATH}")
