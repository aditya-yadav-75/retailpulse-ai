"""SQLite historical storage & auditability layer for RETAILPULSE AI.

Stores daily KPI snapshots, source metadata, rejected records, generated AI
briefs, approval lifecycle transitions, workflow execution logs, email delivery
history, and audit events using parameterized SQL with non-destructive schema
migrations and indexes.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from config.settings import DATABASE_PATH


@contextmanager
def get_connection(db_path: Path = DATABASE_PATH) -> Iterator[sqlite3.Connection]:
    """Yield a SQLite connection with row_factory enabled."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _column_exists(conn: sqlite3.Connection, table: str, column: str) -> bool:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(r["name"] == column for r in rows)


def _migrate_schema(conn: sqlite3.Connection) -> None:
    """Apply non-destructive additive migrations for existing SQLite databases."""
    if not _column_exists(conn, "daily_kpi_snapshots", "currency"):
        conn.execute("ALTER TABLE daily_kpi_snapshots ADD COLUMN currency TEXT NOT NULL DEFAULT 'INR'")
    if not _column_exists(conn, "daily_kpi_snapshots", "data_quality_score"):
        conn.execute("ALTER TABLE daily_kpi_snapshots ADD COLUMN data_quality_score REAL NOT NULL DEFAULT 0.0")

    if not _column_exists(conn, "source_metadata_history", "completeness_pct"):
        conn.execute("ALTER TABLE source_metadata_history ADD COLUMN completeness_pct REAL NOT NULL DEFAULT 0.0")
    if not _column_exists(conn, "source_metadata_history", "data_quality_score"):
        conn.execute("ALTER TABLE source_metadata_history ADD COLUMN data_quality_score REAL NOT NULL DEFAULT 0.0")
    if not _column_exists(conn, "source_metadata_history", "reliability_classification"):
        conn.execute("ALTER TABLE source_metadata_history ADD COLUMN reliability_classification TEXT NOT NULL DEFAULT 'MISSING'")
    if not _column_exists(conn, "source_metadata_history", "last_successful_ingestion_at"):
        conn.execute("ALTER TABLE source_metadata_history ADD COLUMN last_successful_ingestion_at TEXT")
    if not _column_exists(conn, "source_metadata_history", "last_attempted_ingestion_at"):
        conn.execute("ALTER TABLE source_metadata_history ADD COLUMN last_attempted_ingestion_at TEXT")

    if not _column_exists(conn, "daily_reports", "currency"):
        conn.execute("ALTER TABLE daily_reports ADD COLUMN currency TEXT NOT NULL DEFAULT 'INR'")
    if not _column_exists(conn, "daily_reports", "reporting_period"):
        conn.execute("ALTER TABLE daily_reports ADD COLUMN reporting_period TEXT")
    if not _column_exists(conn, "daily_reports", "workflow_run_id"):
        conn.execute("ALTER TABLE daily_reports ADD COLUMN workflow_run_id TEXT")


def init_db(db_path: Path = DATABASE_PATH) -> None:
    """Initialize all SQLite tables, indexes, and additive migrations."""
    with get_connection(db_path) as conn:
        cur = conn.cursor()
        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS daily_kpi_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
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
            );

            CREATE TABLE IF NOT EXISTS source_metadata_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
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
                errors_json TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS rejected_records_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                snapshot_id TEXT NOT NULL,
                reporting_date TEXT NOT NULL,
                source_name TEXT NOT NULL,
                recorded_at TEXT NOT NULL,
                record_id TEXT,
                rejection_reason TEXT NOT NULL,
                raw_row_json TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS daily_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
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
                html_path TEXT
            );

            CREATE TABLE IF NOT EXISTS report_approval_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                report_id TEXT NOT NULL,
                previous_status TEXT,
                new_status TEXT NOT NULL,
                actor TEXT NOT NULL,
                comment TEXT,
                changed_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS email_delivery_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                report_id TEXT NOT NULL,
                recipient_email TEXT NOT NULL,
                delivery_status TEXT NOT NULL,
                detail TEXT,
                attempted_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS workflow_executions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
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
            );

            CREATE TABLE IF NOT EXISTS audit_trail (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                event_type TEXT NOT NULL,
                component TEXT NOT NULL,
                status TEXT NOT NULL,
                message TEXT NOT NULL,
                details_json TEXT NOT NULL
            );
            """
        )
        _migrate_schema(conn)
        cur.executescript(
            """
            CREATE INDEX IF NOT EXISTS idx_kpi_rep_date ON daily_kpi_snapshots(reporting_date);
            CREATE INDEX IF NOT EXISTS idx_src_snap ON source_metadata_history(snapshot_id);
            CREATE INDEX IF NOT EXISTS idx_rej_snap ON rejected_records_history(snapshot_id);
            CREATE INDEX IF NOT EXISTS idx_rpt_date ON daily_reports(reporting_date);
            CREATE INDEX IF NOT EXISTS idx_appr_rpt ON report_approval_history(report_id);
            CREATE INDEX IF NOT EXISTS idx_email_rpt ON email_delivery_history(report_id);
            CREATE INDEX IF NOT EXISTS idx_wf_date ON workflow_executions(reporting_date);
            """
        )


def insert_audit_event(
    timestamp: str,
    event_type: str,
    component: str,
    status: str,
    message: str,
    details: Dict[str, Any],
    db_path: Path = DATABASE_PATH,
) -> None:
    init_db(db_path)
    with get_connection(db_path) as conn:
        conn.execute(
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
) -> str:
    """Persist an immutable KPI snapshot, source metadata, and rejected records."""
    init_db(db_path)
    snapshot_id = f"SNAP-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"
    sales = bundle_dict.get("sales", {})
    inv = bundle_dict.get("inventory", {})
    wf = bundle_dict.get("workforce", {})
    fb = bundle_dict.get("feedback", {})
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with get_connection(db_path) as conn:
        conn.execute(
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
            conn.execute(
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
                    conn.execute(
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
    db_path: Path = DATABASE_PATH,
) -> str:
    """Save a generated daily brief to report history with initial approval lifecycle event."""
    init_db(db_path)
    report_id = f"RPT-{reporting_date.replace('-', '')}-{uuid.uuid4().hex[:6].upper()}"
    currency = analytics_dict.get("currency", "INR")
    reporting_period = analytics_dict.get("reporting_period", f"Daily Brief — {reporting_date}")
    with get_connection(db_path) as conn:
        conn.execute(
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
        conn.execute(
            """
            INSERT INTO report_approval_history (
                report_id, previous_status, new_status, actor, comment, changed_at
            ) VALUES (?, 'DRAFT', ?, 'SYSTEM', 'Report generated from validated snapshot.', ?)
            """,
            (report_id, initial_status, generated_at),
        )
    return report_id


def update_report_approval(
    report_id: str,
    status: str,
    approved_by: str,
    comment: str = "",
    db_path: Path = DATABASE_PATH,
) -> None:
    """Update manager approval status and record transition in approval history."""
    init_db(db_path)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT approval_status FROM daily_reports WHERE report_id = ?",
            (report_id,),
        ).fetchone()
        prev_status = row["approval_status"] if row else None
        conn.execute(
            """
            UPDATE daily_reports
            SET approval_status = ?, approved_by = ?, approved_at = ?
            WHERE report_id = ?
            """,
            (status, approved_by, now_str, report_id),
        )
        conn.execute(
            """
            INSERT INTO report_approval_history (
                report_id, previous_status, new_status, actor, comment, changed_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (report_id, prev_status, status, approved_by, comment, now_str),
        )


def mark_report_emailed(
    report_id: str,
    recipient_email: str,
    db_path: Path = DATABASE_PATH,
) -> None:
    """Record email delivery timestamp, recipient, and DELIVERED lifecycle transition."""
    init_db(db_path)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT approval_status FROM daily_reports WHERE report_id = ?",
            (report_id,),
        ).fetchone()
        prev_status = row["approval_status"] if row else None
        conn.execute(
            """
            UPDATE daily_reports
            SET recipient_email = ?, email_sent_at = ?, approval_status = 'DELIVERED'
            WHERE report_id = ?
            """,
            (recipient_email, now_str, report_id),
        )
        conn.execute(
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
) -> None:
    """Log every email delivery attempt (DELIVERED, FAILED, BLOCKED)."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO email_delivery_history (
                report_id, recipient_email, delivery_status, detail, attempted_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (report_id, recipient_email, delivery_status, detail, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        )


def list_email_delivery_history(limit: int = 25, db_path: Path = DATABASE_PATH) -> List[Dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM email_delivery_history ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def list_report_approval_history(report_id: str, db_path: Path = DATABASE_PATH) -> List[Dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM report_approval_history WHERE report_id = ? ORDER BY id ASC",
            (report_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def list_daily_reports(limit: int = 30, db_path: Path = DATABASE_PATH) -> List[Dict[str, Any]]:
    """Return recent saved daily reports ordered newest first."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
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
        ).fetchall()
    return [dict(r) for r in rows]


def get_daily_report(report_id: str, db_path: Path = DATABASE_PATH) -> Optional[Dict[str, Any]]:
    """Fetch full details of a saved daily report."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM daily_reports WHERE report_id = ?",
            (report_id,),
        ).fetchone()
    if not row:
        return None
    d = dict(row)
    d["analytics"] = json.loads(d.pop("analytics_json"))
    d["ai_brief"] = json.loads(d.pop("ai_brief_json"))
    return d


def get_latest_valid_kpi_before(
    reporting_date: str,
    db_path: Path = DATABASE_PATH,
) -> Optional[Dict[str, Any]]:
    """Fetch the most recent KPI snapshot strictly before reporting_date."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT * FROM daily_kpi_snapshots
            WHERE reporting_date < ?
            ORDER BY reporting_date DESC, id DESC
            LIMIT 1
            """,
            (reporting_date,),
        ).fetchone()
    if not row:
        return None
    d = dict(row)
    d["kpis"] = json.loads(d.pop("kpis_json"))
    return d


def list_kpi_snapshots(limit: int = 30, db_path: Path = DATABASE_PATH) -> List[Dict[str, Any]]:
    """List historical daily KPI snapshots."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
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
        ).fetchall()
    return [dict(r) for r in rows]


def save_workflow_execution(log_dict: Dict[str, Any], db_path: Path = DATABASE_PATH) -> None:
    """Persist or update a workflow execution log."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO workflow_executions (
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


def list_workflow_executions(limit: int = 25, db_path: Path = DATABASE_PATH) -> List[Dict[str, Any]]:
    """Return recent workflow execution runs."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM workflow_executions ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    results = []
    for r in rows:
        d = dict(r)
        d["steps_completed"] = json.loads(d.pop("steps_json"))
        d["warnings"] = json.loads(d.pop("warnings_json"))
        results.append(d)
    return results


def list_audit_events(limit: int = 50, db_path: Path = DATABASE_PATH) -> List[Dict[str, Any]]:
    """Return recent audit trail events."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM audit_trail ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    results = []
    for r in rows:
        d = dict(r)
        d["details"] = json.loads(d.pop("details_json"))
        results.append(d)
    return results


def get_database_health(db_path: Path = DATABASE_PATH) -> Dict[str, Any]:
    """Return SQLite table counts and file size for system health inspection."""
    init_db(db_path)
    size_kb = round(db_path.stat().st_size / 1024.0, 2) if db_path.exists() else 0.0
    tables = [
        "daily_kpi_snapshots",
        "source_metadata_history",
        "rejected_records_history",
        "daily_reports",
        "report_approval_history",
        "email_delivery_history",
        "workflow_executions",
        "audit_trail",
    ]
    counts: Dict[str, int] = {}
    with get_connection(db_path) as conn:
        for t in tables:
            row = conn.execute(f"SELECT COUNT(*) AS cnt FROM {t}").fetchone()
            counts[t] = int(row["cnt"]) if row else 0
    return {
        "status": "CONNECTED",
        "path": str(db_path),
        "size_kb": size_kb,
        "table_counts": counts,
    }
