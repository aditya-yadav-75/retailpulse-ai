"""Audit trail utilities for RETAILPULSE AI."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from core.database import insert_audit_event


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def local_now_iso() -> str:
    """Return current local timestamp in ISO-8601 format."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def record_audit_event(
    event_type: str,
    component: str,
    message: str,
    status: str = "INFO",
    details: Optional[Dict[str, Any]] = None,
) -> None:
    """Persist an immutable audit trail entry to SQLite."""
    insert_audit_event(
        timestamp=local_now_iso(),
        event_type=event_type,
        component=component,
        status=status,
        message=message,
        details=details or {},
    )
