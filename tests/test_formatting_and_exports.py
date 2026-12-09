"""Tests for Indian currency formatting, Excel 8-sheet formulas, and 4-page PDF exports."""

from __future__ import annotations

import io
from datetime import date, datetime
from pathlib import Path

import openpyxl
import pandas as pd

from ai.ai_analyzer import generate_daily_brief
from core.analytics import build_analytics_bundle
from core.formatting import format_currency
from core.validator import (
    validate_feedback,
    validate_inventory,
    validate_sales,
    validate_staffing,
)
from reports.excel_generator import export_daily_brief_excel_bytes
from reports.html_generator import render_daily_brief_html
from reports.pdf_generator import generate_daily_brief_pdf


def test_indian_currency_formatting():
    assert format_currency(125000.0, "INR") == "₹1,25,000.00"
    assert format_currency(1250000.0, "INR") == "₹12,50,000.00"
    assert format_currency(950.0, "INR") == "₹950.00"
    assert format_currency(-4500.5, "INR") == "-₹4,500.50"
    assert format_currency(1250.0, "USD") == "$1,250.00"
    assert format_currency(None, "INR") == "N/A"


def test_reports_export_consistent_inr_snapshot(tmp_path: Path):
    rep_date = date.today().isoformat()
    now_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    s_df = pd.DataFrame([{"transaction_id": "T1", "transaction_date": rep_date, "product_id": "P1", "product_name": "Headphones", "category": "Electronics", "quantity": 2, "unit_price": 4999.0, "discount": 0.0, "total_amount": 9998.0, "payment_method": "UPI", "is_synthetic_demo": True}])
    i_df = pd.DataFrame([{"product_id": "P1", "product_name": "Headphones", "category": "Electronics", "available_stock": 0, "reorder_level": 10, "maximum_stock": 50, "unit_cost": 2850.0, "last_updated": now_ts, "is_synthetic_demo": True}])
    w_df = pd.DataFrame([{"employee_id": "E1", "employee_name": "Aarav", "department": "Sales", "shift": "Morning", "scheduled_date": rep_date, "attendance_status": "Present", "check_in": "09:00", "check_out": "17:00", "hours_worked": 8, "is_synthetic_demo": True}])
    f_df = pd.DataFrame([{"feedback_id": "F1", "feedback_date": rep_date, "customer_rating": 4, "feedback_text": "Fast UPI checkout", "product_id": "P1", "category": "Electronics", "channel": "In-Store", "is_synthetic_demo": True}])

    vals = {
        "sales": validate_sales(s_df, "s.csv", now_ts, rep_date),
        "inventory": validate_inventory(i_df, "i.csv", now_ts, rep_date),
        "staffing": validate_staffing(w_df, "w.csv", now_ts, rep_date),
        "feedback": validate_feedback(f_df, "f.csv", now_ts, rep_date),
    }
    bundle = build_analytics_bundle(vals, rep_date, currency="INR")
    brief = generate_daily_brief(bundle, offline_demo_mode=True)

    # HTML includes INR formatted total
    html_str = render_daily_brief_html(bundle, brief, report_id="RPT-TEST")
    assert "₹9,998.00" in html_str
    assert "A. Executive Summary" in html_str

    # PDF creates valid non-empty file
    pdf_path = generate_daily_brief_pdf(bundle, brief, output_path=tmp_path / "brief.pdf", report_id="RPT-TEST")
    assert pdf_path.exists()
    assert pdf_path.stat().st_size > 2000

    # Excel has 8 sheets and formula cells
    xlsx_bytes = export_daily_brief_excel_bytes(bundle, brief, validations=vals, report_id="RPT-TEST")
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
    assert len(wb.sheetnames) == 8
    assert "=SUM(" in str(wb["Sales"]["D3"].value)
