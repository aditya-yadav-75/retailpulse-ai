"""Unified Database & Auditability Layer (SQLite + PostgreSQL) for RETAILPULSE AI.

Implements:
- Non-destructive schema initialization & versioned migrations
- Foreign keys, unique constraints, and performance indexes
- Strict state-machine enforcement for report approval lifecycle:
  DRAFT -> PENDING_APPROVAL -> APPROVED -> SENDING -> DELIVERED
  and PENDING_APPROVAL -> REJECTED
- Atomic delivery locking preventing concurrent or duplicate email sends
- User & RBAC persistence (`users` table)
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from config.settings import DATABASE_PATH, get_database_url
from core.db_backend import get_db_session, is_postgres_url

ALLOWED_APPROVAL_TRANSITIONS: Dict[str, set[str]] = {
    "DRAFT": {"PENDING_APPROVAL"},
    "PENDING_APPROVAL": {"APPROVED", "REJECTED"},
    "APPROVED": {"SENDING", "DELIVERED"},
    "SENDING": {"APPROVED", "DELIVERED"},
    "REJECTED": set(),
    "DELIVERED": set(),
}

APPROVER_ROLES = {"Admin", "Manager"}


def _pk_ddl(backend: str) -> str:
    return "SERIAL PRIMARY KEY" if backend == "postgres" else "INTEGER PRIMARY KEY AUTOINCREMENT"


def _blob_ddl(backend: str) -> str:
    return "BYTEA" if backend == "postgres" else "BLOB"


def init_db(
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> None:
    """Initialize tables, constraints, indexes, and non-destructive migrations."""
    with get_db_session(db_path=db_path, database_url=database_url) as db:
        pk = _pk_ddl(db.backend)
        blob = _blob_ddl(db.backend)

        ddl_statements = [
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                description TEXT NOT NULL,
                applied_at TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS users (
                id {pk},
                username TEXT UNIQUE NOT NULL,
                full_name TEXT NOT NULL,
                role TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                must_change_password INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                last_login_at TEXT
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS daily_kpi_snapshots (
                id {pk},
                snapshot_id TEXT UNIQUE NOT NULL,
                reporting_date TEXT NOT NULL,
                reporting_period TEXT NOT NULL,
                currency TEXT NOT NULL DEFAULT 'INR',
                generated_at TEXT NOT NULL,
                is_synthetic_demo INTEGER NOT NULL DEFAULT 0,
                reliability_status TEXT NOT NULL,
                data_quality_score REAL NOT NULL DEFAULT 0.0,
                can_support_conclusion INTEGER NOT NULL DEFAULT 0,
                total_revenue REAL,
                total_units_sold INTEGER,
                total_transactions INTEGER,
                average_transaction_value REAL,
                revenue_growth_pct REAL,
                low_stock_count INTEGER,
                out_of_stock_count INTEGER,
                attendance_percentage REAL,
                average_rating REAL,
                negative_feedback_pct REAL,
                kpis_json TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS source_metadata_history (
                id {pk},
                snapshot_id TEXT NOT NULL,
                reporting_date TEXT NOT NULL,
                source_name TEXT NOT NULL,
                file_name TEXT,
                source_timestamp TEXT,
                last_processing_time TEXT,
                last_successful_ingestion_at TEXT,
                last_attempted_ingestion_at TEXT,
                record_count INTEGER NOT NULL DEFAULT 0,
                accepted_count INTEGER NOT NULL DEFAULT 0,
                rejected_count INTEGER NOT NULL DEFAULT 0,
                completeness_pct REAL NOT NULL DEFAULT 0.0,
                data_quality_score REAL NOT NULL DEFAULT 0.0,
                status TEXT NOT NULL,
                reliability_classification TEXT NOT NULL DEFAULT 'MISSING',
                duplicate_records INTEGER NOT NULL DEFAULT 0,
                missing_fields_json TEXT NOT NULL,
                warnings_json TEXT NOT NULL,
                errors_json TEXT NOT NULL,
                FOREIGN KEY (snapshot_id) REFERENCES daily_kpi_snapshots(snapshot_id) ON DELETE CASCADE
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS rejected_records_history (
                id {pk},
                snapshot_id TEXT NOT NULL,
                reporting_date TEXT NOT NULL,
                source_name TEXT NOT NULL,
                recorded_at TEXT NOT NULL,
                record_id TEXT,
                rejection_reason TEXT NOT NULL,
                raw_row_json TEXT NOT NULL,
                FOREIGN KEY (snapshot_id) REFERENCES daily_kpi_snapshots(snapshot_id) ON DELETE CASCADE
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS daily_reports (
                id {pk},
                report_id TEXT UNIQUE NOT NULL,
                snapshot_id TEXT NOT NULL,
                workflow_run_id TEXT,
                reporting_date TEXT NOT NULL,
                reporting_period TEXT,
                currency TEXT NOT NULL DEFAULT 'INR',
                generated_at TEXT NOT NULL,
                ai_mode TEXT NOT NULL,
                model_used TEXT NOT NULL,
                is_synthetic_demo INTEGER NOT NULL DEFAULT 0,
                approval_status TEXT NOT NULL DEFAULT 'PENDING_APPROVAL',
                approved_by TEXT,
                approved_at TEXT,
                recipient_email TEXT,
                email_sent_at TEXT,
                analytics_json TEXT NOT NULL,
                ai_brief_json TEXT NOT NULL,
                pdf_path TEXT,
                html_path TEXT,
                FOREIGN KEY (snapshot_id) REFERENCES daily_kpi_snapshots(snapshot_id)
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS report_artifacts (
                id {pk},
                report_id TEXT NOT NULL,
                artifact_type TEXT NOT NULL,
                file_name TEXT NOT NULL,
                content_bytes {blob} NOT NULL,
                size_bytes INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(report_id, artifact_type),
                FOREIGN KEY (report_id) REFERENCES daily_reports(report_id) ON DELETE CASCADE
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS report_approval_history (
                id {pk},
                report_id TEXT NOT NULL,
                previous_status TEXT,
                new_status TEXT NOT NULL,
                actor TEXT NOT NULL,
                comment TEXT,
                changed_at TEXT NOT NULL,
                FOREIGN KEY (report_id) REFERENCES daily_reports(report_id) ON DELETE CASCADE
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS email_delivery_history (
                id {pk},
                report_id TEXT NOT NULL,
                recipient_email TEXT NOT NULL,
                delivery_status TEXT NOT NULL,
                detail TEXT,
                attempted_at TEXT NOT NULL,
                FOREIGN KEY (report_id) REFERENCES daily_reports(report_id) ON DELETE CASCADE
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS workflow_executions (
                id {pk},
                run_id TEXT UNIQUE NOT NULL,
                started_at TEXT NOT NULL,
                finished_at TEXT,
                trigger_type TEXT NOT NULL,
                reporting_date TEXT NOT NULL,
                status TEXT NOT NULL,
                steps_json TEXT NOT NULL,
                warnings_json TEXT NOT NULL,
                error_message TEXT,
                report_id TEXT
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS audit_trail (
                id {pk},
                timestamp TEXT NOT NULL,
                event_type TEXT NOT NULL,
                component TEXT NOT NULL,
                status TEXT NOT NULL,
                message TEXT NOT NULL,
                details_json TEXT NOT NULL
            )
            """,
        ]
        for stmt in ddl_statements:
            db.execute(stmt)

        # Additive SQLite column migrations for legacy local DBs
        if db.backend == "sqlite":
            _migrate_sqlite_legacy_columns(db)

        index_statements = [
            "CREATE INDEX IF NOT EXISTS idx_users_username ON users(username)",
            "CREATE INDEX IF NOT EXISTS idx_kpi_rep_date ON daily_kpi_snapshots(reporting_date)",
            "CREATE INDEX IF NOT EXISTS idx_src_snap ON source_metadata_history(snapshot_id)",
            "CREATE INDEX IF NOT EXISTS idx_rej_snap ON rejected_records_history(snapshot_id)",
            "CREATE INDEX IF NOT EXISTS idx_rpt_date ON daily_reports(reporting_date)",
            "CREATE INDEX IF NOT EXISTS idx_rpt_status ON daily_reports(approval_status)",
            "CREATE INDEX IF NOT EXISTS idx_art_rpt ON report_artifacts(report_id)",
            "CREATE INDEX IF NOT EXISTS idx_appr_rpt ON report_approval_history(report_id)",
            "CREATE INDEX IF NOT EXISTS idx_email_rpt ON email_delivery_history(report_id)",
            "CREATE INDEX IF NOT EXISTS idx_wf_date ON workflow_executions(reporting_date)",
            "CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_trail(timestamp)",
        ]
        for idx_sql in index_statements:
            db.execute(idx_sql)

        # Record baseline migration v1 & v2 idempotently
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        for ver, desc in [
            (1, "Baseline schema: KPIs, source metadata, reports, workflow, audit"),
            (2, "Hardened schema: users RBAC, report_artifacts persistent storage, FK & lifecycle"),
        ]:
            exists = db.fetchone("SELECT version FROM schema_migrations WHERE version = ?", (ver,))
            if not exists:
                db.execute(
                    "INSERT INTO schema_migrations (version, description, applied_at) VALUES (?, ?, ?)",
                    (ver, desc, now_str),
                )


def _sqlite_column_exists(db: Any, table: str, column: str) -> bool:
    rows = db.fetchall(f"PRAGMA table_info({table})")
    return any(r["name"] == column for r in rows)


def _migrate_sqlite_legacy_columns(db: Any) -> None:
    alters = [
        ("daily_kpi_snapshots", "currency", "TEXT NOT NULL DEFAULT 'INR'"),
        ("daily_kpi_snapshots", "data_quality_score", "REAL NOT NULL DEFAULT 0.0"),
        ("source_metadata_history", "completeness_pct", "REAL NOT NULL DEFAULT 0.0"),
        ("source_metadata_history", "data_quality_score", "REAL NOT NULL DEFAULT 0.0"),
        ("source_metadata_history", "reliability_classification", "TEXT NOT NULL DEFAULT 'MISSING'"),
        ("source_metadata_history", "last_successful_ingestion_at", "TEXT"),
        ("source_metadata_history", "last_attempted_ingestion_at", "TEXT"),
        ("daily_reports", "currency", "TEXT NOT NULL DEFAULT 'INR'"),
        ("daily_reports", "reporting_period", "TEXT"),
        ("daily_reports", "workflow_run_id", "TEXT"),
    ]
    for tbl, col, ddl in alters:
        if not _sqlite_column_exists(db, tbl, col):
            db.execute(f"ALTER TABLE {tbl} ADD COLUMN {col} {ddl}")


def insert_audit_event(
    timestamp: str,
    event_type: str,
    component: str,
    status: str,
    message: str,
    details: Dict[str, Any],
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> None:
    init_db(db_path=db_path, database_url=database_url)
    with get_db_session(db_path=db_path, database_url=database_url) as db:
        db.execute(
            """
            INSERT INTO audit_trail (timestamp, event_type, component, status, message, details_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (timestamp, event_type, component, status, message, json.dumps(details, default=str)),
        )


def save_kpi_snapshot(
    bundle_dict: Dict[str, Any],
    rejected_rows_by_source: Optional[Dict[str, List[Dict[str, Any]]]] = None,
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> str:
    """Persist an immutable KPI snapshot, source metadata, and rejected records."""
    init_db(db_path=db_path, database_url=database_url)
    snapshot_id = f"SNAP-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"
    sales = bundle_dict.get("sales", {})
    inv = bundle_dict.get("inventory", {})
    wf = bundle_dict.get("workforce", {})
    fb = bundle_dict.get("feedback", {})
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with get_db_session(db_path=db_path, database_url=database_url) as db:
        db.execute(
            """
            INSERT INTO daily_kpi_snapshots (
                snapshot_id, reporting_date, reporting_period, currency, generated_at,
                is_synthetic_demo, reliability_status, data_quality_score, can_support_conclusion,
                total_revenue, total_units_sold, total_transactions,
                average_transaction_value, revenue_growth_pct,
                low_stock_count, out_of_stock_count,
                attendance_percentage, average_rating, negative_feedback_pct,
                kpis_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                snapshot_id,
                bundle_dict["reporting_date"],
                bundle_dict["reporting_period"],
                bundle_dict.get("currency", "INR"),
                bundle_dict["generated_at"],
                1 if bundle_dict.get("is_synthetic_demo") else 0,
                bundle_dict.get("reliability_status", "INSUFFICIENT"),
                float(bundle_dict.get("data_quality_score", 0.0)),
                1 if bundle_dict.get("can_support_reliable_conclusion") else 0,
                sales.get("total_revenue"),
                sales.get("total_units_sold"),
                sales.get("total_transactions"),
                sales.get("average_transaction_value"),
                sales.get("revenue_growth_pct"),
                inv.get("low_stock_count"),
                inv.get("out_of_stock_count"),
                wf.get("attendance_percentage"),
                fb.get("average_rating"),
                fb.get("negative_pct"),
                json.dumps(bundle_dict, default=str),
            ),
        )

        for sname, smeta in bundle_dict.get("sources", {}).items():
            db.execute(
                """
                INSERT INTO source_metadata_history (
                    snapshot_id, reporting_date, source_name, file_name,
                    source_timestamp, last_processing_time,
                    last_successful_ingestion_at, last_attempted_ingestion_at,
                    record_count, accepted_count, rejected_count,
                    completeness_pct, data_quality_score, status,
                    reliability_classification, duplicate_records,
                    missing_fields_json, warnings_json, errors_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    snapshot_id,
                    bundle_dict["reporting_date"],
                    sname,
                    smeta.get("file_name"),
                    smeta.get("source_timestamp"),
                    smeta.get("last_processing_time"),
                    smeta.get("last_successful_ingestion_at"),
                    smeta.get("last_attempted_ingestion_at"),
                    smeta.get("record_count", 0),
                    smeta.get("accepted_count", 0),
                    smeta.get("rejected_count", 0),
                    float(smeta.get("completeness_pct", 0.0)),
                    float(smeta.get("data_quality_score", 0.0)),
                    smeta.get("status", "Missing"),
                    smeta.get("reliability_classification", "MISSING"),
                    smeta.get("duplicate_records", 0),
                    json.dumps(smeta.get("missing_fields", [])),
                    json.dumps(smeta.get("warnings", [])),
                    json.dumps(smeta.get("errors", [])),
                ),
            )

        if rejected_rows_by_source:
            for sname, rows in rejected_rows_by_source.items():
                for row in rows[:500]:
                    rec_id = (
                        row.get("transaction_id")
                        or row.get("product_id")
                        or row.get("employee_id")
                        or row.get("feedback_id")
                    )
                    db.execute(
                        """
                        INSERT INTO rejected_records_history (
                            snapshot_id, reporting_date, source_name, recorded_at,
                            record_id, rejection_reason, raw_row_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            snapshot_id,
                            bundle_dict["reporting_date"],
                            sname,
                            now_str,
                            str(rec_id) if rec_id is not None else None,
                            str(row.get("rejection_reason", "Validation error")),
                            json.dumps(row, default=str),
                        ),
                    )
    return snapshot_id


def save_daily_report(
    snapshot_id: str,
    reporting_date: str,
    generated_at: str,
    ai_mode: str,
    model_used: str,
    is_synthetic_demo: bool,
    analytics_dict: Dict[str, Any],
    ai_brief_dict: Dict[str, Any],
    pdf_path: Optional[str] = None,
    html_path: Optional[str] = None,
    workflow_run_id: Optional[str] = None,
    initial_status: str = "PENDING_APPROVAL",
    report_id_override: Optional[str] = None,
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> str:
    """Save a generated daily brief with DRAFT -> PENDING_APPROVAL lifecycle audit."""
    init_db(db_path=db_path, database_url=database_url)
    if initial_status not in {"DRAFT", "PENDING_APPROVAL"}:
        raise ValueError(f"Invalid initial report status '{initial_status}'.")
    report_id = report_id_override or f"RPT-{reporting_date.replace('-', '')}-{uuid.uuid4().hex[:6].upper()}"
    currency = analytics_dict.get("currency", "INR")
    reporting_period = analytics_dict.get("reporting_period", f"Daily Brief — {reporting_date}")

    with get_db_session(db_path=db_path, database_url=database_url) as db:
        db.execute(
            """
            INSERT INTO daily_reports (
                report_id, snapshot_id, workflow_run_id, reporting_date, reporting_period,
                currency, generated_at, ai_mode, model_used, is_synthetic_demo,
                approval_status, analytics_json, ai_brief_json, pdf_path, html_path
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                report_id,
                snapshot_id,
                workflow_run_id,
                reporting_date,
                reporting_period,
                currency,
                generated_at,
                ai_mode,
                model_used,
                1 if is_synthetic_demo else 0,
                initial_status,
                json.dumps(analytics_dict, default=str),
                json.dumps(ai_brief_dict, default=str),
                pdf_path,
                html_path,
            ),
        )
        db.execute(
            """
            INSERT INTO report_approval_history (
                report_id, previous_status, new_status, actor, comment, changed_at
            ) VALUES (?, 'DRAFT', ?, 'SYSTEM', 'Report generated from validated snapshot.', ?)
            """,
            (report_id, initial_status, generated_at),
        )
    return report_id


def update_report_paths(
    report_id: str,
    pdf_path: Optional[str],
    html_path: Optional[str],
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> None:
    """Update stored artifact references on a report."""
    init_db(db_path=db_path, database_url=database_url)
    with get_db_session(db_path=db_path, database_url=database_url) as db:
        db.execute(
            "UPDATE daily_reports SET pdf_path = ?, html_path = ? WHERE report_id = ?",
            (pdf_path, html_path, report_id),
        )


def update_report_approval(
    report_id: str,
    status: str,
    approved_by: str,
    comment: str = "",
    actor_role: str = "Manager",
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> None:
    """Enforce RBAC and valid approval lifecycle transitions at the database layer."""
    init_db(db_path=db_path, database_url=database_url)
    if actor_role not in APPROVER_ROLES:
        raise PermissionError(
            f"Role '{actor_role}' is not authorized to change report approval status. Required: Admin or Manager."
        )

    target_status = status.strip().upper()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_db_session(db_path=db_path, database_url=database_url) as db:
        row = db.fetchone(
            "SELECT approval_status FROM daily_reports WHERE report_id = ?",
            (report_id,),
        )
        if not row:
            raise ValueError(f"Report '{report_id}' not found.")

        prev_status = row["approval_status"]
        allowed_next = ALLOWED_APPROVAL_TRANSITIONS.get(prev_status, set())
        if target_status not in allowed_next:
            raise ValueError(
                f"Forbidden lifecycle transition for {report_id}: '{prev_status}' -> '{target_status}'."
            )

        db.execute(
            """
            UPDATE daily_reports
            SET approval_status = ?, approved_by = ?, approved_at = ?
            WHERE report_id = ?
            """,
            (target_status, approved_by, now_str, report_id),
        )
        db.execute(
            """
            INSERT INTO report_approval_history (
                report_id, previous_status, new_status, actor, comment, changed_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (report_id, prev_status, target_status, f"{approved_by} ({actor_role})", comment, now_str),
        )


def acquire_report_delivery_lock(
    report_id: str,
    actor_username: str,
    actor_role: str = "Manager",
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> None:
    """Atomically transition APPROVED -> SENDING to prevent concurrent/duplicate email sends."""
    init_db(db_path=db_path, database_url=database_url)
    if actor_role not in APPROVER_ROLES:
        raise PermissionError(
            f"Role '{actor_role}' is not authorized to deliver reports. Required: Admin or Manager."
        )
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_db_session(db_path=db_path, database_url=database_url) as db:
        row = db.fetchone(
            "SELECT approval_status, email_sent_at, recipient_email FROM daily_reports WHERE report_id = ?",
            (report_id,),
        )
        if not row:
            raise ValueError(f"Report '{report_id}' not found.")
        status = row["approval_status"]
        if status == "DELIVERED" or row.get("email_sent_at"):
            raise ValueError(
                f"Duplicate delivery prevented: Report '{report_id}' was already delivered to "
                f"{row.get('recipient_email')} at {row.get('email_sent_at')}."
            )
        if status == "SENDING":
            raise ValueError(f"Concurrent delivery in progress for report '{report_id}'.")
        if status != "APPROVED":
            raise ValueError(
                f"Report '{report_id}' has status '{status}'. Only APPROVED reports can be delivered."
            )

        cur = db.execute(
            """
            UPDATE daily_reports
            SET approval_status = 'SENDING'
            WHERE report_id = ? AND approval_status = 'APPROVED' AND email_sent_at IS NULL
            """,
            (report_id,),
        )
        if cur.rowcount == 0:
            raise ValueError(f"Unable to acquire delivery lock for report '{report_id}'.")
        db.execute(
            """
            INSERT INTO report_approval_history (
                report_id, previous_status, new_status, actor, comment, changed_at
            ) VALUES (?, 'APPROVED', 'SENDING', ?, 'Acquired exclusive SMTP delivery lock.', ?)
            """,
            (report_id, f"{actor_username} ({actor_role})", now_str),
        )


def release_report_delivery_lock_on_failure(
    report_id: str,
    error_detail: str,
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> None:
    """Roll back SENDING -> APPROVED when SMTP fails so status is never DELIVERED."""
    init_db(db_path=db_path, database_url=database_url)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_db_session(db_path=db_path, database_url=database_url) as db:
        row = db.fetchone(
            "SELECT approval_status FROM daily_reports WHERE report_id = ?",
            (report_id,),
        )
        if row and row["approval_status"] == "SENDING":
            db.execute(
                "UPDATE daily_reports SET approval_status = 'APPROVED' WHERE report_id = ?",
                (report_id,),
            )
            db.execute(
                """
                INSERT INTO report_approval_history (
                    report_id, previous_status, new_status, actor, comment, changed_at
                ) VALUES (?, 'SENDING', 'APPROVED', 'SMTP_DELIVERY', ?, ?)
                """,
                (report_id, f"Delivery failed; rolled back lock: {error_detail[:200]}", now_str),
            )


def mark_report_emailed(
    report_id: str,
    recipient_email: str,
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> None:
    """Finalize transition SENDING/APPROVED -> DELIVERED after confirmed SMTP send."""
    init_db(db_path=db_path, database_url=database_url)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_db_session(db_path=db_path, database_url=database_url) as db:
        row = db.fetchone(
            "SELECT approval_status FROM daily_reports WHERE report_id = ?",
            (report_id,),
        )
        if not row:
            raise ValueError(f"Report '{report_id}' not found.")
        prev_status = row["approval_status"]
        if prev_status not in {"APPROVED", "SENDING"}:
            raise ValueError(
                f"Cannot mark report '{report_id}' as DELIVERED from status '{prev_status}'."
            )
        db.execute(
            """
            UPDATE daily_reports
            SET recipient_email = ?, email_sent_at = ?, approval_status = 'DELIVERED'
            WHERE report_id = ?
            """,
            (recipient_email, now_str, report_id),
        )
        db.execute(
            """
            INSERT INTO report_approval_history (
                report_id, previous_status, new_status, actor, comment, changed_at
            ) VALUES (?, ?, 'DELIVERED', 'SMTP_DELIVERY', ?, ?)
            """,
            (report_id, prev_status, f"Delivered to {recipient_email}", now_str),
        )


def log_email_delivery_attempt(
    report_id: str,
    recipient_email: str,
    delivery_status: str,
    detail: str,
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> None:
    """Log every email delivery attempt (DELIVERED, FAILED, BLOCKED)."""
    init_db(db_path=db_path, database_url=database_url)
    with get_db_session(db_path=db_path, database_url=database_url) as db:
        db.execute(
            """
            INSERT INTO email_delivery_history (
                report_id, recipient_email, delivery_status, detail, attempted_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (report_id, recipient_email, delivery_status, detail, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        )


def list_email_delivery_history(
    limit: int = 25,
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> List[Dict[str, Any]]:
    init_db(db_path=db_path, database_url=database_url)
    with get_db_session(db_path=db_path, database_url=database_url) as db:
        return db.fetchall(
            "SELECT * FROM email_delivery_history ORDER BY id DESC LIMIT ?",
            (limit,),
        )


def list_report_approval_history(
    report_id: str,
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> List[Dict[str, Any]]:
    init_db(db_path=db_path, database_url=database_url)
    with get_db_session(db_path=db_path, database_url=database_url) as db:
        return db.fetchall(
            "SELECT * FROM report_approval_history WHERE report_id = ? ORDER BY id ASC",
            (report_id,),
        )


def list_daily_reports(
    limit: int = 30,
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Return recent saved daily reports ordered newest first."""
    init_db(db_path=db_path, database_url=database_url)
    with get_db_session(db_path=db_path, database_url=database_url) as db:
        return db.fetchall(
            """
            SELECT report_id, snapshot_id, workflow_run_id, reporting_date, reporting_period,
                   currency, generated_at, ai_mode, model_used, is_synthetic_demo,
                   approval_status, approved_by, approved_at, recipient_email, email_sent_at,
                   pdf_path, html_path
            FROM daily_reports
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        )


def get_daily_report(
    report_id: str,
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Fetch full details of a saved daily report."""
    init_db(db_path=db_path, database_url=database_url)
    with get_db_session(db_path=db_path, database_url=database_url) as db:
        row = db.fetchone(
            "SELECT * FROM daily_reports WHERE report_id = ?",
            (report_id,),
        )
    if not row:
        return None
    row["analytics"] = json.loads(row.pop("analytics_json"))
    row["ai_brief"] = json.loads(row.pop("ai_brief_json"))
    return row


def get_latest_valid_kpi_before(
    reporting_date: str,
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Fetch the most recent KPI snapshot strictly before reporting_date."""
    init_db(db_path=db_path, database_url=database_url)
    with get_db_session(db_path=db_path, database_url=database_url) as db:
        row = db.fetchone(
            """
            SELECT * FROM daily_kpi_snapshots
            WHERE reporting_date < ?
            ORDER BY reporting_date DESC, id DESC
            LIMIT 1
            """,
            (reporting_date,),
        )
    if not row:
        return None
    row["kpis"] = json.loads(row.pop("kpis_json"))
    return row


def list_kpi_snapshots(
    limit: int = 30,
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """List historical daily KPI snapshots."""
    init_db(db_path=db_path, database_url=database_url)
    with get_db_session(db_path=db_path, database_url=database_url) as db:
        return db.fetchall(
            """
            SELECT snapshot_id, reporting_date, reporting_period, currency, generated_at,
                   is_synthetic_demo, reliability_status, data_quality_score,
                   total_revenue, total_units_sold, total_transactions,
                   average_transaction_value, revenue_growth_pct, low_stock_count,
                   out_of_stock_count, attendance_percentage, average_rating,
                   negative_feedback_pct
            FROM daily_kpi_snapshots
            ORDER BY reporting_date DESC, id DESC
            LIMIT ?
            """,
            (limit,),
        )


def save_workflow_execution(
    log_dict: Dict[str, Any],
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> None:
    """Persist or update a workflow execution log."""
    init_db(db_path=db_path, database_url=database_url)
    with get_db_session(db_path=db_path, database_url=database_url) as db:
        existing = db.fetchone(
            "SELECT run_id FROM workflow_executions WHERE run_id = ?",
            (log_dict["run_id"],),
        )
        if existing:
            db.execute(
                """
                UPDATE workflow_executions
                SET started_at = ?, finished_at = ?, trigger_type = ?, reporting_date = ?,
                    status = ?, steps_json = ?, warnings_json = ?, error_message = ?, report_id = ?
                WHERE run_id = ?
                """,
                (
                    log_dict["started_at"],
                    log_dict.get("finished_at"),
                    log_dict["trigger_type"],
                    log_dict["reporting_date"],
                    log_dict["status"],
                    json.dumps(log_dict.get("steps_completed", [])),
                    json.dumps(log_dict.get("warnings", [])),
                    log_dict.get("error_message"),
                    log_dict.get("report_id"),
                    log_dict["run_id"],
                ),
            )
        else:
            db.execute(
                """
                INSERT INTO workflow_executions (
                    run_id, started_at, finished_at, trigger_type, reporting_date,
                    status, steps_json, warnings_json, error_message, report_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    log_dict["run_id"],
                    log_dict["started_at"],
                    log_dict.get("finished_at"),
                    log_dict["trigger_type"],
                    log_dict["reporting_date"],
                    log_dict["status"],
                    json.dumps(log_dict.get("steps_completed", [])),
                    json.dumps(log_dict.get("warnings", [])),
                    log_dict.get("error_message"),
                    log_dict.get("report_id"),
                ),
            )


def list_workflow_executions(
    limit: int = 25,
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Return recent workflow execution runs."""
    init_db(db_path=db_path, database_url=database_url)
    with get_db_session(db_path=db_path, database_url=database_url) as db:
        rows = db.fetchall(
            "SELECT * FROM workflow_executions ORDER BY id DESC LIMIT ?",
            (limit,),
        )
    for d in rows:
        d["steps_completed"] = json.loads(d.pop("steps_json"))
        d["warnings"] = json.loads(d.pop("warnings_json"))
    return rows


def list_audit_events(
    limit: int = 50,
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Return recent audit trail events."""
    init_db(db_path=db_path, database_url=database_url)
    with get_db_session(db_path=db_path, database_url=database_url) as db:
        rows = db.fetchall(
            "SELECT * FROM audit_trail ORDER BY id DESC LIMIT ?",
            (limit,),
        )
    for d in rows:
        d["details"] = json.loads(d.pop("details_json"))
    return rows


def get_database_health(
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> Dict[str, Any]:
    """Return active database engine status, table counts, and migration version."""
    init_db(db_path=db_path, database_url=database_url)
    url = database_url if database_url is not None else get_database_url()
    backend = "PostgreSQL" if is_postgres_url(url) else "SQLite"
    size_kb = round(db_path.stat().st_size / 1024.0, 2) if backend == "SQLite" and db_path.exists() else 0.0
    tables = [
        "users",
        "daily_kpi_snapshots",
        "source_metadata_history",
        "rejected_records_history",
        "daily_reports",
        "report_artifacts",
        "report_approval_history",
        "email_delivery_history",
        "workflow_executions",
        "audit_trail",
    ]
    counts: Dict[str, int] = {}
    with get_db_session(db_path=db_path, database_url=database_url) as db:
        for t in tables:
            row = db.fetchone(f"SELECT COUNT(*) AS cnt FROM {t}")
            counts[t] = int(row["cnt"]) if row else 0
        mig = db.fetchone("SELECT MAX(version) AS max_ver FROM schema_migrations")
        schema_ver = int(mig["max_ver"]) if mig and mig.get("max_ver") is not None else 0

    return {
        "status": "CONNECTED",
        "backend": backend,
        "schema_version": schema_ver,
        "path": "[PostgreSQL DATABASE_URL]" if backend == "PostgreSQL" else str(db_path),
        "size_kb": size_kb,
        "table_counts": counts,
    }
