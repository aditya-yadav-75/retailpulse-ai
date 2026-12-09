"""AI input sanitization, response validation, and offline fallback tests."""

from __future__ import annotations

import json
from datetime import date, datetime

import pandas as pd

from ai.ai_analyzer import build_ai_input_payload, generate_daily_brief
from ai.response_validator import validate_ai_json_response
from core.analytics import build_analytics_bundle
from core.validator import (
    validate_feedback,
    validate_inventory,
    validate_sales,
    validate_staffing,
)


def _make_partial_bundle():
    rep_date = date.today().isoformat()
    now_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    s_df = pd.DataFrame(
        [{"transaction_id": "T1", "transaction_date": rep_date, "product_id": "P1", "product_name": "Item", "category": "Grocery", "quantity": 2, "unit_price": 15.0, "discount": 0.0, "total_amount": 30.0, "payment_method": "Cash", "is_synthetic_demo": True}]
    )
    vals = {
        "sales": validate_sales(s_df, "s.csv", now_ts, rep_date),
        "inventory": validate_inventory(None, reporting_date=rep_date),
        "staffing": validate_staffing(None, reporting_date=rep_date),
        "feedback": validate_feedback(None, reporting_date=rep_date),
    }
    return build_analytics_bundle(vals, rep_date)


def test_ai_payload_excludes_secrets_and_marks_untrusted():
    bundle = _make_partial_bundle()
    payload = build_ai_input_payload(bundle)
    serialized = json.dumps(payload)
    assert "api_key" not in serialized.lower()
    assert "password" not in serialized.lower()
    assert payload["is_synthetic_demo"] is True


def test_response_validator_rejects_concealed_missing_feeds():
    bundle = _make_partial_bundle()
    bad_json = json.dumps(
        {
            "executive_summary": "This synthetic demo report shows strong performance across the store.",
            "sales_performance": "Revenue was $30.00.",
            "inventory_alerts": "Everything is fine.",
            "workforce_overview": "Full attendance.",
            "customer_feedback": "Customers are happy.",
            "key_changes": ["Sales reached $30.00."],
            "priority_actions": [],
            "data_quality": "All feeds look great and complete.",  # conceals missing feeds!
            "missing_feeds": [],
            "source_timestamps": {},
        }
    )
    brief, errors = validate_ai_json_response(bad_json, bundle, "gemini-2.5-flash")
    assert brief is None
    assert len(errors) >= 1


def test_offline_demo_mode_never_claims_live_gemini():
    bundle = _make_partial_bundle()
    brief = generate_daily_brief(bundle, api_key="", offline_demo_mode=True)
    assert brief.mode == "offline_demo"
    assert "offline" in brief.model_used.lower()
    assert brief.is_synthetic_demo is True
    assert len(brief.missing_feeds) == 3
