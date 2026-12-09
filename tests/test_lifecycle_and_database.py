"""Database schema, transaction rollback, artifact storage, and strict approval lifecycle tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from core.database import (
    acquire_report_delivery_lock,
    get_daily_report,
    get_database_health,
    init_db,
    list_report_approval_history,
    mark_report_emailed,
    release_report_delivery_lock_on_failure,
    save_daily_report,
    save_kpi_snapshot,
    update_report_approval,
)
from core.db_backend import get_db_session
from core.storage import load_report_artifact, save_report_artifact


def _seed_pending_report(db_path: Path) -> str:
    init_db(db_path=db_path)
    snap_id = save_kpi_snapshot(
        {
            "reporting_date": "2026-12-09",
            "reporting_period": "Daily Brief — 2026-12-09",
            "currency": "INR",
            "generated_at": "2026-12-09 12:00:00",
            "is_synthetic_demo": True,
            "reliability_status": "COMPLETE",
            "data_quality_score": 100.0,
            "can_support_reliable_conclusion": True,
            "sales": {"total_revenue": 1000.0},
            "inventory": {},
            "workforce": {},
            "feedback": {},
            "sources": {},
        },
        db_path=db_path,
    )
    return save_daily_report(
        snapshot_id=snap_id,
        reporting_date="2026-12-09",
        generated_at="2026-12-09 12:00:00",
        ai_mode="offline_demo",
        model_used="offline-deterministic-rule-engine",
        is_synthetic_demo=True,
        analytics_dict={"reporting_date": "2026-12-09", "currency": "INR"},
        ai_brief_dict={"executive_summary": "Verified brief"},
        initial_status="PENDING_APPROVAL",
        db_path=db_path,
    )


def test_permitted_and_forbidden_approval_transitions(tmp_path: Path):
    db_file = tmp_path / "lifecycle.db"
    rpt_id = _seed_pending_report(db_file)

    # Analyst cannot approve or reject
    with pytest.raises(PermissionError):
        update_report_approval(rpt_id, "APPROVED", "analyst_user", actor_role="Analyst", db_path=db_file)

    # Pending report cannot acquire delivery lock
    with pytest.raises(ValueError):
        acquire_report_delivery_lock(rpt_id, "mgr", actor_role="Manager", db_path=db_file)

    # Manager approves: PENDING_APPROVAL -> APPROVED
    update_report_approval(rpt_id, "APPROVED", "mgr_user", "Looks good", actor_role="Manager", db_path=db_file)
    assert get_daily_report(rpt_id, db_path=db_file)["approval_status"] == "APPROVED"

    # Cannot reject after approval
    with pytest.raises(ValueError):
        update_report_approval(rpt_id, "REJECTED", "mgr_user", actor_role="Manager", db_path=db_file)

    # Acquire lock -> SENDING, simulate SMTP failure -> rollback to APPROVED
    acquire_report_delivery_lock(rpt_id, "mgr_user", actor_role="Manager", db_path=db_file)
    assert get_daily_report(rpt_id, db_path=db_file)["approval_status"] == "SENDING"

    # Concurrent lock attempt must fail
    with pytest.raises(ValueError):
        acquire_report_delivery_lock(rpt_id, "mgr_user", actor_role="Manager", db_path=db_file)

    release_report_delivery_lock_on_failure(rpt_id, "SMTP timeout", db_path=db_file)
    assert get_daily_report(rpt_id, db_path=db_file)["approval_status"] == "APPROVED"

    # Retry delivery -> DELIVERED
    acquire_report_delivery_lock(rpt_id, "mgr_user", actor_role="Manager", db_path=db_file)
    mark_report_emailed(rpt_id, "manager@example.com", db_path=db_file)
    final_rec = get_daily_report(rpt_id, db_path=db_file)
    assert final_rec["approval_status"] == "DELIVERED"

    # Delivered report cannot be modified or approved again
    with pytest.raises(ValueError):
        update_report_approval(rpt_id, "APPROVED", "mgr_user", actor_role="Manager", db_path=db_file)
    with pytest.raises(ValueError):
        acquire_report_delivery_lock(rpt_id, "mgr_user", actor_role="Manager", db_path=db_file)

    hist = list_report_approval_history(rpt_id, db_path=db_file)
    assert len(hist) >= 6


def test_rejected_report_cannot_be_approved_or_delivered(tmp_path: Path):
    db_file = tmp_path / "rejected.db"
    rpt_id = _seed_pending_report(db_file)
    update_report_approval(rpt_id, "REJECTED", "admin_user", "Numbers need review", actor_role="Admin", db_path=db_file)

    with pytest.raises(ValueError):
        update_report_approval(rpt_id, "APPROVED", "admin_user", actor_role="Admin", db_path=db_file)
    with pytest.raises(ValueError):
        acquire_report_delivery_lock(rpt_id, "admin_user", actor_role="Admin", db_path=db_file)


def test_transaction_rollback_and_persistent_artifact_storage(tmp_path: Path):
    db_file = tmp_path / "tx_test.db"
    rpt_id = _seed_pending_report(db_file)

    # Transaction rollback on error
    with pytest.raises(RuntimeError):
        with get_db_session(db_path=db_file) as db:
            db.execute("UPDATE daily_reports SET approved_by = 'SHOULD_ROLLBACK' WHERE report_id = ?", (rpt_id,))
            raise RuntimeError("Simulated DB error")

    assert get_daily_report(rpt_id, db_path=db_file)["approved_by"] is None

    # Artifact storage persists bytes in DB even if local file deleted
    local_dir = tmp_path / "gen"
    _uri, local_path = save_report_artifact(
        report_id=rpt_id,
        artifact_type="pdf",
        file_name="brief.pdf",
        content_bytes=b"%PDF-1.4 sample content",
        local_dir=local_dir,
        db_path=db_file,
    )
    Path(local_path).unlink()  # simulate ephemeral cloud filesystem loss
    loaded = load_report_artifact(rpt_id, "pdf", local_path_hint=local_path, db_path=db_file)
    assert loaded == b"%PDF-1.4 sample content"

    health = get_database_health(db_path=db_file)
    assert health["backend"] == "SQLite"
    assert health["schema_version"] >= 2
