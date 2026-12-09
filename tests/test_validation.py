"""Data validation engine tests for RETAILPULSE AI."""

from __future__ import annotations

from datetime import date, datetime

import pandas as pd

from core.models import SourceStatus
from core.validator import validate_feedback, validate_inventory, validate_sales


def test_sales_rejects_duplicates_negatives_and_inconsistent_totals():
    rep_date = date.today().isoformat()
    now_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    df = pd.DataFrame(
        [
            # Valid
            {"transaction_id": "T1", "transaction_date": rep_date, "product_id": "P1", "product_name": "N1", "category": "Grocery", "quantity": 2, "unit_price": 10.0, "discount": 0.0, "total_amount": 20.0, "payment_method": "Cash"},
            # Duplicate T1
            {"transaction_id": "T1", "transaction_date": rep_date, "product_id": "P1", "product_name": "N1", "category": "Grocery", "quantity": 2, "unit_price": 10.0, "discount": 0.0, "total_amount": 20.0, "payment_method": "Cash"},
            # Negative quantity
            {"transaction_id": "T2", "transaction_date": rep_date, "product_id": "P1", "product_name": "N1", "category": "Grocery", "quantity": -1, "unit_price": 10.0, "discount": 0.0, "total_amount": -10.0, "payment_method": "Cash"},
            # Inconsistent total
            {"transaction_id": "T3", "transaction_date": rep_date, "product_id": "P1", "product_name": "N1", "category": "Grocery", "quantity": 2, "unit_price": 10.0, "discount": 0.0, "total_amount": 99.0, "payment_method": "Cash"},
        ]
    )
    res = validate_sales(df, "sales.csv", now_ts, rep_date)
    assert res.metadata.record_count == 4
    assert res.metadata.accepted_count == 1
    assert res.metadata.rejected_count == 3
    assert res.metadata.duplicate_records == 1
    assert res.metadata.status == SourceStatus.INCOMPLETE
    assert len(res.rejected_df) == 3
    assert "rejection_reason" in res.rejected_df.columns


def test_missing_columns_marks_source_invalid():
    df = pd.DataFrame([{"transaction_id": "T1", "amount": 50}])
    res = validate_sales(df, "bad_cols.csv", reporting_date=date.today().isoformat())
    assert res.metadata.status == SourceStatus.INVALID
    assert len(res.metadata.missing_fields) > 0
    assert res.accepted_df.empty


def test_negative_inventory_stock_is_rejected():
    now_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    df = pd.DataFrame(
        [
            {"product_id": "P1", "product_name": "Item", "category": "Electronics", "available_stock": -5, "reorder_level": 5, "maximum_stock": 20, "unit_cost": 10.0, "last_updated": now_ts},
        ]
    )
    res = validate_inventory(df, "inv.csv", now_ts, date.today().isoformat())
    assert res.metadata.status == SourceStatus.INVALID
    assert res.metadata.rejected_count == 1


def test_feedback_out_of_range_rating_rejected():
    rep_date = date.today().isoformat()
    now_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    df = pd.DataFrame(
        [
            {"feedback_id": "FB1", "feedback_date": rep_date, "customer_rating": 6, "feedback_text": "Too high", "product_id": "P1", "category": "Grocery", "channel": "Online"},
            {"feedback_id": "FB2", "feedback_date": rep_date, "customer_rating": 4, "feedback_text": "Solid", "product_id": "P1", "category": "Grocery", "channel": "Online"},
        ]
    )
    res = validate_feedback(df, "fb.csv", now_ts, rep_date)
    assert res.metadata.accepted_count == 1
    assert res.metadata.rejected_count == 1


def test_xlsx_upload_ingestion_and_refund_handling():
    import io
    from core.data_loader import load_uploaded_dataframe
    from core.analytics import calculate_sales_kpis

    rep_date = date.today().isoformat()
    now_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    df = pd.DataFrame(
        [
            {"transaction_id": "S1", "transaction_date": rep_date, "product_id": "P1", "product_name": "Item", "category": "Electronics", "quantity": 2, "unit_price": 1000.0, "discount": 100.0, "total_amount": 1900.0, "payment_method": "UPI", "transaction_type": "Sale"},
            {"transaction_id": "R1", "transaction_date": rep_date, "product_id": "P1", "product_name": "Item", "category": "Electronics", "quantity": -1, "unit_price": 1000.0, "discount": 0.0, "total_amount": -1000.0, "payment_method": "UPI", "transaction_type": "Refund"},
        ]
    )
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False)

    loaded_df, is_empty, err = load_uploaded_dataframe(buf.getvalue(), "sales.xlsx")
    assert err is None and not is_empty
    res = validate_sales(loaded_df, "sales.xlsx", now_ts, rep_date)
    assert res.metadata.accepted_count == 2
    kpi = calculate_sales_kpis(res, rep_date, currency="INR")
    assert kpi.gross_revenue == 2000.0
    assert kpi.total_discounts == 100.0
    assert kpi.refund_count == 1
    assert kpi.refund_amount == 1000.0
    assert kpi.total_revenue == 900.0
