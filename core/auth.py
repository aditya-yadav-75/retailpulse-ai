"""Authentication & Role-Based Access Control (RBAC) for RETAILPULSE AI.

Roles:
- Admin: Full access (users, settings, data sources, reports, approvals, delivery, automation)
- Manager: Operational dashboards, analytics, report generation, approvals, approved delivery
- Analyst: Read-only access (dashboards, analytics, historical reports, data quality)

Uses bcrypt password hashing, never stores plaintext passwords, never hardcodes
administrator credentials, and separates local demonstration mode from production auth.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import bcrypt

from config.settings import DATABASE_PATH, get_admin_bootstrap_config
from core.audit import record_audit_event
from core.database import init_db
from core.db_backend import get_db_session

VALID_ROLES = ("Admin", "Manager", "Analyst")

ROLE_PERMISSIONS: Dict[str, Set[str]] = {
    "Admin": {
        "view_dashboards",
        "view_analytics",
        "view_reports",
        "view_data_quality",
        "manage_data_sources",
        "generate_reports",
        "approve_reports",
        "deliver_reports",
        "manage_automation",
        "manage_settings",
        "manage_users",
    },
    "Manager": {
        "view_dashboards",
        "view_analytics",
        "view_reports",
        "view_data_quality",
        "generate_reports",
        "approve_reports",
        "deliver_reports",
    },
    "Analyst": {
        "view_dashboards",
        "view_analytics",
        "view_reports",
        "view_data_quality",
    },
}

NAV_PAGE_PERMISSIONS: Dict[str, str] = {
    "01 — Overview": "view_dashboards",
    "02 — Sales": "view_analytics",
    "03 — Inventory": "view_analytics",
    "04 — Workforce": "view_analytics",
    "05 — Customer Insights": "view_analytics",
    "06 — Daily Intelligence": "view_reports",
    "07 — Data Sources": "view_data_quality",
    "08 — Automation": "manage_automation",
    "09 — Validation Lab": "view_data_quality",
    "10 — Settings": "manage_settings",
}


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    if not plain_password or len(plain_password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(plain_password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    if not plain_password or not password_hash:
        return False
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except Exception:
        return False


def has_permission(user: Optional[Dict[str, Any]], permission: str) -> bool:
    """Check whether an authenticated user session has a specific permission."""
    if not user or not user.get("is_active", True):
        return False
    role = str(user.get("role", ""))
    return permission in ROLE_PERMISSIONS.get(role, set())


def require_permission(user: Optional[Dict[str, Any]], permission: str) -> None:
    """Server-side RBAC guard raising PermissionError on unauthorized actions."""
    if not user:
        raise PermissionError("Authentication required to perform this operation.")
    if not has_permission(user, permission):
        raise PermissionError(
            f"Access denied: role '{user.get('role')}' lacks required permission '{permission}'."
        )


def count_users(
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> int:
    init_db(db_path=db_path, database_url=database_url)
    with get_db_session(db_path=db_path, database_url=database_url) as db:
        row = db.fetchone("SELECT COUNT(*) AS cnt FROM users")
        return int(row["cnt"]) if row else 0


def bootstrap_initial_admin(
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> Tuple[bool, str]:
    """Provision initial Admin account from env/secrets if zero users exist.

    Never hardcodes fallback passwords. Returns (provisioned_or_ready, message).
    """
    init_db(db_path=db_path, database_url=database_url)
    if count_users(db_path=db_path, database_url=database_url) > 0:
        return True, "User accounts initialized."

    admin_user, admin_pw = get_admin_bootstrap_config()
    if not admin_pw or len(admin_pw) < 8:
        return (
            False,
            "No user accounts exist yet. Configure `ADMIN_INITIAL_PASSWORD` (>= 8 chars) "
            "in `.env` or Streamlit Secrets (or create an admin below in local mode) to provision the initial Admin user.",
        )

    create_user(
        username=admin_user,
        full_name="System Administrator",
        role="Admin",
        password=admin_pw,
        must_change_password=False,
        db_path=db_path,
        database_url=database_url,
    )
    return True, f"Provisioned initial Admin account '{admin_user}' from environment/secrets."


def create_user(
    username: str,
    full_name: str,
    role: str,
    password: str,
    must_change_password: bool = False,
    actor_user: Optional[Dict[str, Any]] = None,
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> Dict[str, Any]:
    """Create a new RBAC user with bcrypt-hashed password."""
    init_db(db_path=db_path, database_url=database_url)
    if actor_user is not None:
        require_permission(actor_user, "manage_users")

    clean_user = username.strip().lower()
    if not clean_user or len(clean_user) < 3:
        raise ValueError("Username must be at least 3 characters.")
    if role not in VALID_ROLES:
        raise ValueError(f"Invalid role '{role}'. Must be one of: {', '.join(VALID_ROLES)}.")

    pw_hash = hash_password(password)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with get_db_session(db_path=db_path, database_url=database_url) as db:
        existing = db.fetchone("SELECT id FROM users WHERE username = ?", (clean_user,))
        if existing:
            raise ValueError(f"Username '{clean_user}' already exists.")
        db.execute(
            """
            INSERT INTO users (
                username, full_name, role, password_hash, is_active,
                must_change_password, created_at
            ) VALUES (?, ?, ?, ?, 1, ?, ?)
            """,
            (clean_user, full_name.strip() or clean_user, role, pw_hash, 1 if must_change_password else 0, now_str),
        )
        created = db.fetchone(
            "SELECT id, username, full_name, role, is_active, must_change_password, created_at, last_login_at FROM users WHERE username = ?",
            (clean_user,),
        )

    record_audit_event(
        event_type="USER_CREATED",
        component="auth",
        status="SUCCESS",
        message=f"Created user '{clean_user}' with role '{role}'.",
        details={"username": clean_user, "role": role},
        db_path=db_path,
        database_url=database_url,
    )
    assert created is not None
    return created


def authenticate_user(
    username: str,
    password: str,
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Verify username and bcrypt password; return sanitized session dict or None."""
    init_db(db_path=db_path, database_url=database_url)
    clean_user = (username or "").strip().lower()
    if not clean_user or not password:
        return None

    with get_db_session(db_path=db_path, database_url=database_url) as db:
        row = db.fetchone("SELECT * FROM users WHERE username = ?", (clean_user,))
        if not row or not row.get("is_active"):
            record_audit_event(
                event_type="LOGIN_FAILED",
                component="auth",
                status="WARNING",
                message=f"Failed login attempt for '{clean_user}'.",
                details={"username": clean_user},
                db_path=db_path,
                database_url=database_url,
            )
            return None
        if not verify_password(password, row["password_hash"]):
            record_audit_event(
                event_type="LOGIN_FAILED",
                component="auth",
                status="WARNING",
                message=f"Invalid password for '{clean_user}'.",
                details={"username": clean_user},
                db_path=db_path,
                database_url=database_url,
            )
            return None

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        db.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (now_str, row["id"]))

    record_audit_event(
        event_type="LOGIN_SUCCESS",
        component="auth",
        status="SUCCESS",
        message=f"User '{clean_user}' ({row['role']}) authenticated.",
        details={"username": clean_user, "role": row["role"]},
        db_path=db_path,
        database_url=database_url,
    )
    return {
        "id": row["id"],
        "username": row["username"],
        "full_name": row["full_name"],
        "role": row["role"],
        "is_active": bool(row["is_active"]),
        "must_change_password": bool(row["must_change_password"]),
        "is_demo_session": False,
        "authenticated_at": datetime.now().isoformat(),
    }


def authenticate_demo_persona(
    role: str,
    is_production: bool,
    offline_demo_mode: bool,
) -> Dict[str, Any]:
    """Return a clearly isolated local demonstration session (strictly forbidden in production)."""
    if is_production or not offline_demo_mode:
        raise PermissionError("Demo login is disabled in production or when Offline Demo Mode is off.")
    if role not in VALID_ROLES:
        raise ValueError(f"Invalid demo role: {role}")
    return {
        "id": 0,
        "username": f"demo_{role.lower()}",
        "full_name": f"Demo {role} (Evaluation)",
        "role": role,
        "is_active": True,
        "must_change_password": False,
        "is_demo_session": True,
        "authenticated_at": datetime.now().isoformat(),
    }


def is_session_expired(user: Optional[Dict[str, Any]], ttl_minutes: int = 480) -> bool:
    """Return True if session timestamp exceeds configured TTL."""
    if not user or not user.get("authenticated_at"):
        return True
    try:
        auth_dt = datetime.fromisoformat(str(user["authenticated_at"]))
        return (datetime.now() - auth_dt) > timedelta(minutes=max(5, int(ttl_minutes)))
    except ValueError:
        return True


def change_password(
    username: str,
    new_password: str,
    current_password: Optional[str] = None,
    actor_user: Optional[Dict[str, Any]] = None,
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> None:
    """Update a user's password (either self-service with current password or Admin reset)."""
    init_db(db_path=db_path, database_url=database_url)
    clean_user = username.strip().lower()
    is_admin_reset = actor_user is not None and has_permission(actor_user, "manage_users") and actor_user.get("username") != clean_user

    with get_db_session(db_path=db_path, database_url=database_url) as db:
        row = db.fetchone("SELECT * FROM users WHERE username = ?", (clean_user,))
        if not row:
            raise ValueError(f"User '{clean_user}' not found.")
        if not is_admin_reset:
            if not current_password or not verify_password(current_password, row["password_hash"]):
                raise PermissionError("Current password is incorrect.")
        new_hash = hash_password(new_password)
        db.execute(
            "UPDATE users SET password_hash = ?, must_change_password = 0 WHERE username = ?",
            (new_hash, clean_user),
        )

    record_audit_event(
        event_type="PASSWORD_CHANGED",
        component="auth",
        status="SUCCESS",
        message=f"Password updated for '{clean_user}' ({'admin reset' if is_admin_reset else 'self-service'}).",
        details={"username": clean_user},
        db_path=db_path,
        database_url=database_url,
    )


def list_users(
    actor_user: Dict[str, Any],
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """List users (Admin only; never returns password hashes)."""
    require_permission(actor_user, "manage_users")
    init_db(db_path=db_path, database_url=database_url)
    with get_db_session(db_path=db_path, database_url=database_url) as db:
        return db.fetchall(
            """
            SELECT id, username, full_name, role, is_active, must_change_password, created_at, last_login_at
            FROM users ORDER BY id ASC
            """
        )


def set_user_active_and_role(
    target_username: str,
    role: str,
    is_active: bool,
    actor_user: Dict[str, Any],
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> None:
    """Admin-only role & active status update."""
    require_permission(actor_user, "manage_users")
    if role not in VALID_ROLES:
        raise ValueError(f"Invalid role '{role}'.")
    clean_target = target_username.strip().lower()
    if clean_target == str(actor_user.get("username", "")).lower() and not is_active:
        raise ValueError("Administrators cannot deactivate their own active account.")
    with get_db_session(db_path=db_path, database_url=database_url) as db:
        db.execute(
            "UPDATE users SET role = ?, is_active = ? WHERE username = ?",
            (role, 1 if is_active else 0, clean_target),
        )
