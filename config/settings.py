"""Configuration management for RETAILPULSE AI.

Loads defaults from environment variables / `.env` and persists runtime user
preferences in `config/runtime_settings.json` without hardcoding or persisting
secrets.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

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

APP_VERSION = "2.0.0"

load_dotenv(BASE_DIR / ".env")


class AppSettings(BaseModel):
    """Typed non-secret runtime settings for RETAILPULSE AI."""

    app_version: str = Field(default=APP_VERSION)
    currency: str = Field(default="INR")
    gemini_model: str = Field(default="gemini-2.5-flash")
    gemini_timeout_seconds: int = Field(default=30, ge=5, le=180)
    offline_demo_mode: bool = Field(default=True)
    theme: str = Field(default="light")
    stale_threshold_hours: int = Field(default=36, ge=1, le=720)
    strict_total_validation: bool = Field(default=True)
    scheduler_enabled: bool = Field(default=False)
    scheduler_hour: int = Field(default=21, ge=0, le=23)
    scheduler_minute: int = Field(default=0, ge=0, le=59)

    # Email settings (no hardcoded personal addresses or passwords)
    smtp_host: str = Field(default="smtp.gmail.com")
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str = Field(default="")
    smtp_use_tls: bool = Field(default=True)
    default_recipient_email: str = Field(default="")

    # Google Sheets settings
    google_service_account_json: str = Field(default="")
    gsheet_sales_url: str = Field(default="")
    gsheet_sales_worksheet: str = Field(default="sales")
    gsheet_inventory_url: str = Field(default="")
    gsheet_inventory_worksheet: str = Field(default="inventory")
    gsheet_staffing_url: str = Field(default="")
    gsheet_staffing_worksheet: str = Field(default="staffing")
    gsheet_feedback_url: str = Field(default="")
    gsheet_feedback_worksheet: str = Field(default="feedback")


def _env_bool(key: str, default: bool) -> bool:
    val = os.getenv(key)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(key: str, default: int) -> int:
    val = os.getenv(key)
    if val is None or not val.strip():
        return default
    try:
        return int(val.strip())
    except ValueError:
        return default


def load_settings() -> AppSettings:
    """Load settings from environment variables, overlaid with runtime JSON."""
    base = AppSettings(
        currency=os.getenv("REPORTING_CURRENCY", "INR").strip().upper(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
        gemini_timeout_seconds=_env_int("GEMINI_TIMEOUT_SECONDS", 30),
        offline_demo_mode=_env_bool("OFFLINE_DEMO_MODE", True),
        theme=os.getenv("DEFAULT_THEME", "light"),
        stale_threshold_hours=_env_int("STALE_THRESHOLD_HOURS", 36),
        strict_total_validation=_env_bool("STRICT_TOTAL_VALIDATION", True),
        scheduler_enabled=_env_bool("SCHEDULER_ENABLED", False),
        scheduler_hour=_env_int("SCHEDULER_HOUR", 21),
        scheduler_minute=_env_int("SCHEDULER_MINUTE", 0),
        smtp_host=os.getenv("SMTP_HOST", "smtp.gmail.com"),
        smtp_port=_env_int("SMTP_PORT", 587),
        smtp_username=os.getenv("SMTP_USERNAME", ""),
        smtp_use_tls=_env_bool("SMTP_USE_TLS", True),
        default_recipient_email=os.getenv("DEFAULT_RECIPIENT_EMAIL", ""),
        google_service_account_json=os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", ""),
        gsheet_sales_url=os.getenv("GSHEET_SALES_URL", ""),
        gsheet_sales_worksheet=os.getenv("GSHEET_SALES_WORKSHEET", "sales"),
        gsheet_inventory_url=os.getenv("GSHEET_INVENTORY_URL", ""),
        gsheet_inventory_worksheet=os.getenv("GSHEET_INVENTORY_WORKSHEET", "inventory"),
        gsheet_staffing_url=os.getenv("GSHEET_STAFFING_URL", ""),
        gsheet_staffing_worksheet=os.getenv("GSHEET_STAFFING_WORKSHEET", "staffing"),
        gsheet_feedback_url=os.getenv("GSHEET_FEEDBACK_URL", ""),
        gsheet_feedback_worksheet=os.getenv("GSHEET_FEEDBACK_WORKSHEET", "feedback"),
    )
    if RUNTIME_SETTINGS_PATH.exists():
        try:
            raw = json.loads(RUNTIME_SETTINGS_PATH.read_text(encoding="utf-8"))
            merged = base.model_dump()
            merged.update({k: v for k, v in raw.items() if k in merged and v is not None})
            return AppSettings(**merged)
        except (OSError, json.JSONDecodeError, ValueError):
            return base
    return base


def save_settings(settings: AppSettings) -> None:
    """Persist non-secret runtime settings to disk."""
    RUNTIME_SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    RUNTIME_SETTINGS_PATH.write_text(
        json.dumps(settings.model_dump(), indent=2),
        encoding="utf-8",
    )


def get_gemini_api_key(override_key: Optional[str] = None) -> str:
    """Resolve Gemini API key from explicit runtime override or environment."""
    if override_key and override_key.strip():
        return override_key.strip()
    return os.getenv("GEMINI_API_KEY", "").strip()


def get_smtp_password(override_password: Optional[str] = None) -> str:
    """Resolve SMTP password from explicit runtime override or environment."""
    if override_password and override_password.strip():
        return override_password.strip()
    return os.getenv("SMTP_PASSWORD", "").strip()


def load_system_prompt() -> str:
    """Read the analyst system prompt from prompts/retail_analyst_system_prompt.txt."""
    if PROMPT_PATH.exists():
        return PROMPT_PATH.read_text(encoding="utf-8").strip()
    raise FileNotFoundError(f"System prompt file not found: {PROMPT_PATH}")
