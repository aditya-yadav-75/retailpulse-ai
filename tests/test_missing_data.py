"""Missing-data, empty-file, stale-feed, and comparison unavailability tests."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pandas as pd

from core.analytics import build_analytics_bundle
from core.models import SourceStatus
from core.validator import (
    validate_feedback,
    validate_inventory,
    validate_sales,
    validate_staffing,
)


def test_distinguishes_missing_empty_zero_records_and_processing_failed():
    rep_date = date.today().isoformat()

    missing = validate_sales(None, reporting_date=rep_date)
    empty = validate_sales(pd.DataFrame(), file_name="empty.csv", reporting_date=rep_date, is_empty_file=True)
    zero_rec = validate_sales(
        pd.DataFrame(columns=["transaction_id", "transaction_date", "product_id", "product_name", "category", "quantity", "unit_price", "discount", "total_amount", "payment_method"]),
        file_name="zero.csv",
        reporting_date=rep_date,
        is_empty_file=False,
    )
    failed = validate_sales(None, file_name="bad.xlsx", reporting_date=rep_date, processing_failed_error="Corrupt zip")

    assert missing.metadata.status == SourceStatus.MISSING
    assert empty.metadata.status == SourceStatus.EMPTY
    assert zero_rec.metadata.status == SourceStatus.VALID_ZERO_RECORDS
    assert failed.metadata.status == SourceStatus.PROCESSING_FAILED


def test_stale_inventory_feed_flagged():
    rep_date = date.today().isoformat()
    old_ts = (datetime.now() - timedelta(days=5)).strftime("%Y-%m-%d %H:%M:%S")
    df = pd.DataFrame(
        [
            {"product_id": "P1", "product_name": "Item", "category": "Grocery", "available_stock": 10, "reorder_level": 5, "maximum_stock": 20, "unit_cost": 4.0, "last_updated": old_ts},
        ]
    )
    res = validate_inventory(df, "inv.csv", source_timestamp=old_ts, reporting_date=rep_date, stale_threshold_hours=36)
    assert res.metadata.status == SourceStatus.STALE


def test_all_missing_feeds_refuses_reliable_conclusion():
    rep_date = date.today().isoformat()
    bundle = build_analytics_bundle(
        {
            "sales": validate_sales(None, reporting_date=rep_date),
            "inventory": validate_inventory(None, reporting_date=rep_date),
            "staffing": validate_staffing(None, reporting_date=rep_date),
            "feedback": validate_feedback(None, reporting_date=rep_date),
        },
        reporting_date=rep_date,
    )
    assert bundle.reliability_status == "MISSING"
    assert not bundle.can_support_reliable_conclusion
    assert bundle.data_quality_score == 0.0
    assert len(bundle.missing_feeds) == 4
