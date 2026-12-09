"""Numerical accuracy unit tests (TC01–TC08 and edge cases) for RETAILPULSE AI."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pandas as pd

from core.analytics import (
    calculate_feedback_kpis,
    calculate_inventory_kpis,
    calculate_sales_kpis,
    calculate_workforce_kpis,
)
from core.validation_lab_runner import run_all_validation_lab_tests
from core.validator import (
    validate_feedback,
    validate_inventory,
    validate_sales,
    validate_staffing,
)


def test_validation_lab_tc01_to_tc28_all_pass():
    results = run_all_validation_lab_tests()
    assert len(results) == 28
    failures = [r for r in results if r["Status"] != "PASS"]
    assert not failures, f"Validation lab failures: {failures}"


def test_zero_denominator_safety():
    rep_date = date.today().isoformat()
    prev_date = (date.today() - timedelta(days=1)).isoformat()
    now_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Zero transactions for rep_date
    df = pd.DataFrame(
        [
            {
                "transaction_id": "TX-OLD",
                "transaction_date": prev_date,
                "product_id": "SKU-1",
                "product_name": "Item",
                "category": "Electronics",
                "quantity": 1,
                "unit_price": 0.0,
                "discount": 0.0,
                "total_amount": 0.0,
                "payment_method": "Cash",
            }
        ]
    )
    res = validate_sales(df, "s.csv", now_ts, rep_date)
    kpi = calculate_sales_kpis(res, rep_date)
    assert kpi.total_revenue == 0.0
    assert kpi.average_transaction_value is None
    assert kpi.revenue_growth_pct is None


def test_workforce_unknown_not_counted_as_absent():
    rep_date = date.today().isoformat()
    now_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    df = pd.DataFrame(
        [
            {"employee_id": "E1", "employee_name": "A", "department": "Sales", "shift": "Morning", "scheduled_date": rep_date, "attendance_status": "Present", "check_in": "09:00", "check_out": "17:00", "hours_worked": 8},
            {"employee_id": "E2", "employee_name": "B", "department": "Sales", "shift": "Morning", "scheduled_date": rep_date, "attendance_status": "Unknown", "check_in": "", "check_out": "", "hours_worked": 0},
            {"employee_id": "E3", "employee_name": "C", "department": "Sales", "shift": "Morning", "scheduled_date": rep_date, "attendance_status": "", "check_in": "", "check_out": "", "hours_worked": 0},
        ]
    )
    res = validate_staffing(df, "staff.csv", now_ts, rep_date)
    kpi = calculate_workforce_kpis(res, rep_date)
    assert kpi.scheduled_employees == 3
    assert kpi.present_employees == 1
    assert kpi.absent_employees == 0
    assert kpi.unknown_status_employees == 2
    assert kpi.attendance_percentage == 33.33


def test_inventory_missing_stock_not_assumed_zero():
    now_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    df = pd.DataFrame(
        [
            {"product_id": "SKU-1", "product_name": "A", "category": "Grocery", "available_stock": None, "reorder_level": 10, "maximum_stock": 50, "unit_cost": 5.0, "last_updated": now_ts},
            {"product_id": "SKU-2", "product_name": "B", "category": "Grocery", "available_stock": 20, "reorder_level": 10, "maximum_stock": 50, "unit_cost": 5.0, "last_updated": now_ts},
        ]
    )
    res = validate_inventory(df, "inv.csv", now_ts, date.today().isoformat())
    assert res.metadata.accepted_count == 1
    assert res.metadata.rejected_count == 1
    kpi = calculate_inventory_kpis(res)
    assert kpi.out_of_stock_count == 0


def test_feedback_rating_and_themes():
    rep_date = date.today().isoformat()
    now_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    df = pd.DataFrame(
        [
            {"feedback_id": "F1", "feedback_date": rep_date, "customer_rating": 1, "feedback_text": "Delivery delay by 3 days", "product_id": "SKU-1", "category": "Electronics", "channel": "Online"},
            {"feedback_id": "F2", "feedback_date": rep_date, "customer_rating": 5, "feedback_text": "Helpful staff and solid packaging", "product_id": "SKU-2", "category": "Accessories", "channel": "In-Store"},
        ]
    )
    res = validate_feedback(df, "fb.csv", now_ts, rep_date)
    kpi = calculate_feedback_kpis(res, rep_date)
    assert kpi.average_rating == 3.0
    assert kpi.negative_pct == 50.0
    assert kpi.common_complaint_themes[0]["theme"] == "Delivery delays"
