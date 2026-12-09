"""End-to-end 15-step workflow, SQLite persistence, approval gate, and report export tests."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from config.settings import AppSettings
from core.data_loader import generate_demo_datasets
from core.database import get_daily_report, init_db, update_report_approval
from core.emailer import send_approved_report_email
from core.scheduler import execute_daily_workflow


def test_end_to_end_demo_workflow_and_approval_gate(tmp_path: Path):
    init_db()
    demo_dir = tmp_path / "demo"
    generate_demo_datasets(end_date=date.today(), output_dir=demo_dir)

    cfg = AppSettings(offline_demo_mode=True)
    log, bundle, brief, vals, report_id = execute_daily_workflow(
        reporting_date=date.today().isoformat(),
        trigger_type="manual",
        settings=cfg,
    )

    assert log.status in {"SUCCESS", "PARTIAL"}
    assert bundle is not None
    assert brief is not None
    assert report_id is not None
    assert bundle.is_synthetic_demo is True

    # Verify demo dataset minimum requirements
    assert vals["sales"].metadata.record_count >= 100
    assert vals["inventory"].metadata.accepted_count >= 20
    assert vals["staffing"].metadata.accepted_count >= 15
    assert vals["feedback"].metadata.accepted_count >= 50

    # Verify files generated
    rec = get_daily_report(report_id)
    assert rec is not None
    assert rec["approval_status"] == "PENDING_APPROVAL"
    assert Path(rec["pdf_path"]).exists()
    assert Path(rec["html_path"]).exists()

    # Email must be blocked until manager approval
    ok_unapproved, msg_unapproved = send_approved_report_email(
        report_id=report_id,
        recipient_email="manager@example.com",
        smtp_host="smtp.example.com",
        smtp_port=587,
        smtp_username="sender@example.com",
        smtp_password="secret",
    )
    assert not ok_unapproved
    assert "approval" in msg_unapproved.lower()

    # Approve report
    update_report_approval(report_id, "APPROVED", "Test Manager")
    rec_after = get_daily_report(report_id)
    assert rec_after["approval_status"] == "APPROVED"
