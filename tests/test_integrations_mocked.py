"""Integration tests with mocked Gemini API, Google Sheets, SMTP transport, and Scheduler."""

from __future__ import annotations

import json
from datetime import date, datetime
from unittest.mock import MagicMock, patch

import pandas as pd

from ai.ai_analyzer import generate_daily_brief
from config.settings import AppSettings
from core.analytics import build_analytics_bundle
from core.database import get_daily_report, init_db, update_report_approval
from core.emailer import send_approved_report_email
from core.scheduler import execute_daily_workflow
from core.sheets_connector import (
    load_from_google_sheet,
    test_gsheet_connection as run_gsheet_connection_test,
)
from core.validator import (
    validate_feedback,
    validate_inventory,
    validate_sales,
    validate_staffing,
)


def test_mocked_gemini_live_structured_brief():
    rep_date = date.today().isoformat()
    now_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    s_df = pd.DataFrame([{"transaction_id": "T1", "transaction_date": rep_date, "product_id": "P1", "product_name": "Headphones", "category": "Electronics", "quantity": 2, "unit_price": 4999.0, "discount": 0.0, "total_amount": 9998.0, "payment_method": "UPI", "is_synthetic_demo": True}])
    vals = {
        "sales": validate_sales(s_df, "s.csv", now_ts, rep_date),
        "inventory": validate_inventory(None, reporting_date=rep_date),
        "staffing": validate_staffing(None, reporting_date=rep_date),
        "feedback": validate_feedback(None, reporting_date=rep_date),
    }
    bundle = build_analytics_bundle(vals, rep_date, currency="INR")

    mock_payload = json.dumps(
        {
            "executive_summary": "Synthetic demonstration data summary: net sales revenue was INR 9,998.00 with missing inventory, staffing, and feedback feeds.",
            "sales_performance": "Net revenue reached INR 9,998.00 across 1 transaction.",
            "inventory_alerts": "Inventory feed is unavailable.",
            "workforce_overview": "Staffing feed is unavailable.",
            "customer_feedback": "Feedback feed is unavailable.",
            "operational_risks": [{"severity": "CRITICAL", "domain": "Data Quality", "risk": "3 feeds missing", "evidence": "inventory, staffing, feedback missing"}],
            "insights": [{"finding": "Partial visibility", "supporting_evidence": "1 of 4 feeds present", "business_impact": "Incomplete brief", "recommended_action": "Upload missing feeds", "priority": 1, "confidence": "HIGH"}],
            "key_changes": ["Prior period baseline unavailable."],
            "priority_actions": [{"priority": 1, "domain": "Data Quality", "issue": "Missing feeds", "action": "Upload inventory, staffing, feedback", "evidence": "3 missing", "expected_impact": "Full visibility", "limitation": "Feeds absent"}],
            "data_quality": "Synthetic demo data active. Missing feeds: inventory, staffing, feedback.",
            "data_reliability_statement": "PARTIAL due to missing inventory, staffing, feedback feeds.",
            "missing_feeds": ["inventory (Missing)", "staffing (Missing)", "feedback (Missing)"],
            "source_timestamps": {"sales": now_ts, "inventory": None, "staffing": None, "feedback": None},
        }
    )

    with patch("ai.ai_analyzer.GeminiClient") as mock_cls:
        instance = mock_cls.return_value
        instance.generate_structured_json.return_value = mock_payload
        brief = generate_daily_brief(bundle, api_key="dummy-key-for-mock", model_name="gemini-2.5-flash", offline_demo_mode=False)

    assert brief.mode == "gemini_live"
    assert brief.validation_passed is True
    assert "9,998.00" in brief.executive_summary


def test_mocked_google_sheets_connector():
    mock_ws = MagicMock()
    mock_ws.get_all_records.return_value = [
        {"transaction_id": "T1", "total_amount": 500.0},
    ]
    mock_sheet = MagicMock()
    mock_sheet.worksheet.return_value = mock_ws
    mock_gc = MagicMock()
    mock_gc.open_by_key.return_value = mock_sheet

    with patch("gspread.service_account_from_dict", return_value=mock_gc):
        df, err = load_from_google_sheet(
            "https://docs.google.com/spreadsheets/d/abc123XYZ/edit",
            worksheet_name="sales",
            service_account_dict={"type": "service_account", "client_email": "bot@example.iam.gserviceaccount.com"},
        )
        assert err is None
        assert df is not None and len(df) == 1

        ok, rows, cols, _msg = run_gsheet_connection_test(
            "abc123XYZ",
            service_account_json_path=None,
            worksheet_name="sales",
            service_account_dict={"type": "service_account"},
        )
        assert ok and rows == 1 and "transaction_id" in cols


def test_mocked_smtp_delivery_end_to_end():
    init_db()
    cfg = AppSettings(offline_demo_mode=True)
    log, _b, _br, _v, report_id = execute_daily_workflow(
        reporting_date=date.today().isoformat(),
        trigger_type="manual",
        settings=cfg,
    )
    assert report_id is not None
    update_report_approval(report_id, "APPROVED", "Manager One", "Approved for send", actor_role="Manager")

    with patch("core.emailer.smtplib.SMTP") as mock_smtp:
        smtp_ctx = mock_smtp.return_value.__enter__.return_value
        ok, msg = send_approved_report_email(
            report_id=report_id,
            recipient_email="director@example.com",
            smtp_host="smtp.example.com",
            smtp_port=587,
            smtp_username="ops@example.com",
            smtp_password="app-password",
            sender_email="ops@example.com",
            actor_username="mgr1",
            actor_role="Manager",
        )
        assert ok, msg
        assert "DELIVERED" in msg
        smtp_ctx.starttls.assert_called_once()
        smtp_ctx.login.assert_called_once()
        smtp_ctx.send_message.assert_called_once()

    rec = get_daily_report(report_id)
    assert rec["approval_status"] == "DELIVERED"
    assert rec["recipient_email"] == "director@example.com"


def test_scheduler_idempotent_duplicate_prevention():
    init_db()
    cfg = AppSettings(offline_demo_mode=True)
    rep_date = "2026-12-01"
    log1, _b1, _br1, _v1, rpt1 = execute_daily_workflow(
        reporting_date=rep_date,
        trigger_type="scheduled",
        settings=cfg,
        prevent_duplicate_scheduled=False,
    )
    assert log1.status in {"SUCCESS", "PARTIAL"}
    assert rpt1 is not None

    # Second scheduled trigger on same reporting_date is prevented
    log2, _b2, _br2, _v2, rpt2 = execute_daily_workflow(
        reporting_date=rep_date,
        trigger_type="scheduled",
        settings=cfg,
        prevent_duplicate_scheduled=True,
    )
    assert log2.status == "SKIPPED_DUPLICATE"
    assert rpt2 == rpt1
