"""Persistent Report Artifact Storage abstraction for RETAILPULSE AI.

Stores generated PDF and HTML report bytes in:
- Local filesystem (`reports/generated/`) when available for convenient dev access
- Database `report_artifacts` table so artifacts survive ephemeral cloud restarts
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple

from config.settings import DATABASE_PATH, REPORTS_GENERATED_DIR
from core.db_backend import get_db_session


def save_report_artifact(
    report_id: str,
    artifact_type: str,  # pdf | html
    file_name: str,
    content_bytes: bytes,
    local_dir: Path = REPORTS_GENERATED_DIR,
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> Tuple[str, str]:
    """Persist artifact bytes to database storage and local filesystem when writable.

    Returns (storage_uri, local_path_or_empty).
    """
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    local_path_str = ""
    try:
        local_dir.mkdir(parents=True, exist_ok=True)
        out = local_dir / file_name
        out.write_bytes(content_bytes)
        local_path_str = str(out)
    except OSError:
        local_path_str = ""

    with get_db_session(db_path=db_path, database_url=database_url) as db:
        existing = db.fetchone(
            "SELECT id FROM report_artifacts WHERE report_id = ? AND artifact_type = ?",
            (report_id, artifact_type),
        )
        if existing:
            db.execute(
                """
                UPDATE report_artifacts
                SET file_name = ?, content_bytes = ?, size_bytes = ?, created_at = ?
                WHERE report_id = ? AND artifact_type = ?
                """,
                (file_name, content_bytes, len(content_bytes), now_str, report_id, artifact_type),
            )
        else:
            db.execute(
                """
                INSERT INTO report_artifacts (
                    report_id, artifact_type, file_name, content_bytes, size_bytes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (report_id, artifact_type, file_name, content_bytes, len(content_bytes), now_str),
            )

    return f"db://report_artifacts/{report_id}/{artifact_type}", local_path_str


def load_report_artifact(
    report_id: str,
    artifact_type: str,
    local_path_hint: Optional[str] = None,
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> Optional[bytes]:
    """Load report bytes from persistent DB storage, falling back to local file."""
    with get_db_session(db_path=db_path, database_url=database_url) as db:
        row = db.fetchone(
            "SELECT content_bytes FROM report_artifacts WHERE report_id = ? AND artifact_type = ?",
            (report_id, artifact_type),
        )
        if row and row.get("content_bytes") is not None:
            return bytes(row["content_bytes"])

    if local_path_hint and Path(local_path_hint).exists():
        return Path(local_path_hint).read_bytes()
    return None
