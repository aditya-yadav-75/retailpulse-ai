"""Executable Validation Lab Suite (TC01–TC28) for RETAILPULSE AI.

Preserves original TC01–TC20 IDs and test intent while adding TC21–TC28 for
INR formatting, Data Quality Score, Inventory Velocity, Workforce Check-In/Out
safeguards, Approval Lifecycle, Duplicate Email Prevention, 8-Sheet Excel, and
SQLite Auditability.
"""

from __future__ import annotations

# ruff: noqa: E402
import io
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import openpyxl
import pandas as pd

from ai.ai_analyzer import generate_daily_brief
from config.settings import AppSettings
from core.analytics import (
    build_analytics_bundle,
    calculate_feedback_kpis,
    calculate_inventory_kpis,
    calculate_sales_kpis,
    calculate_workforce_kpis,
)
from core.database import (
    get_daily_report,
    init_db,
    list_report_approval_history,
    mark_report_emailed,
    update_report_approval,
)
from core.emailer import send_approved_report_email
from core.formatting import format_currency
from core.models import SourceStatus
from core.scheduler import execute_daily_workflow
from core.validator import (
    validate_feedback,
    validate_inventory,
    validate_sales,
    validate_staffing,
)
from reports.excel_generator import export_daily_brief_excel_bytes


def _sample_sales_df(rep_date: str, prev_date: str) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "transaction_id": "TX-1",
                "transaction_date": rep_date,
                "product_id": "SKU-1",
                "product_name": "Item A",
                "category": "Electronics",
                "quantity": 2,
                "unit_price": 100.0,
                "discount": 10.0,
                "total_amount": 190.0,
                "payment_method": "Card",
            },
            {
                "transaction_id": "TX-2",
                "transaction_date": rep_date,
                "product_id": "SKU-2",
                "product_name": "Item B",
                "category": "Accessories",
                "quantity": 3,
                "unit_price": 50.0,
                "discount": 0.0,
                "total_amount": 150.0,
                "payment_method": "UPI",
            },
            {
                "transaction_id": "TX-0",
                "transaction_date": prev_date,
                "product_id": "SKU-1",
                "product_name": "Item A",
                "category": "Electronics",
                "quantity": 2,
                "unit_price": 100.0,
                "discount": 0.0,
                "total_amount": 200.0,
                "payment_method": "Card",
            },
        ]
    )


def _sample_inventory_df(ts: str) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "product_id": "SKU-1",
                "product_name": "Headphones",
                "category": "Electronics",
                "available_stock": 4,
                "reorder_level": 10,
                "maximum_stock": 50,
                "unit_cost": 50.0,
                "last_updated": ts,
            },
            {
                "product_id": "SKU-2",
                "product_name": "USB Cable",
                "category": "Accessories",
                "available_stock": 0,
                "reorder_level": 15,
                "maximum_stock": 100,
                "unit_cost": 5.0,
                "last_updated": ts,
            },
            {
                "product_id": "SKU-3",
                "product_name": "Desk Lamp",
                "category": "Electronics",
                "available_stock": 30,
                "reorder_level": 10,
                "maximum_stock": 40,
                "unit_cost": 20.0,
                "last_updated": ts,
            },
        ]
    )


def _sample_staffing_df(rep_date: str) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"employee_id": "E1", "employee_name": "A", "department": "Sales", "shift": "Morning", "scheduled_date": rep_date, "attendance_status": "Present", "check_in": "09:00", "check_out": "17:00", "hours_worked": 8},
            {"employee_id": "E2", "employee_name": "B", "department": "Sales", "shift": "Morning", "scheduled_date": rep_date, "attendance_status": "Present", "check_in": "09:00", "check_out": "17:00", "hours_worked": 8},
            {"employee_id": "E3", "employee_name": "C", "department": "Checkout", "shift": "Evening", "scheduled_date": rep_date, "attendance_status": "Absent", "check_in": "", "check_out": "", "hours_worked": 0},
            {"employee_id": "E4", "employee_name": "D", "department": "Inventory", "shift": "Evening", "scheduled_date": rep_date, "attendance_status": "Unknown", "check_in": "", "check_out": "", "hours_worked": 0},
        ]
    )


def _sample_feedback_df(rep_date: str) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"feedback_id": "F1", "feedback_date": rep_date, "customer_rating": 5, "feedback_text": "Great service", "product_id": "SKU-1", "category": "Electronics", "channel": "In-Store"},
            {"feedback_id": "F2", "feedback_date": rep_date, "customer_rating": 4, "feedback_text": "Good product", "product_id": "SKU-2", "category": "Accessories", "channel": "Online"},
            {"feedback_id": "F3", "feedback_date": rep_date, "customer_rating": 3, "feedback_text": "Okay item", "product_id": "SKU-3", "category": "Electronics", "channel": "App"},
            {"feedback_id": "F4", "feedback_date": rep_date, "customer_rating": 2, "feedback_text": "Delivery delay was frustrating", "product_id": "SKU-1", "category": "Electronics", "channel": "Online"},
        ]
    )


def run_all_validation_lab_tests() -> List[Dict[str, Any]]:
    """Execute TC01 through TC28 live and return structured test outcome rows."""
    today = date.today()
    rep_date = today.isoformat()
    prev_date = (today - timedelta(days=1)).isoformat()
    now_ts = datetime.combine(today, datetime.min.time()).strftime("%Y-%m-%d 18:00:00")

    sales_df = _sample_sales_df(rep_date, prev_date)
    inv_df = _sample_inventory_df(now_ts)
    staff_df = _sample_staffing_df(rep_date)
    fb_df = _sample_feedback_df(rep_date)

    s_val = validate_sales(sales_df, "sales.csv", now_ts, rep_date)
    i_val = validate_inventory(inv_df, "inv.csv", now_ts, rep_date)
    w_val = validate_staffing(staff_df, "staff.csv", now_ts, rep_date)
    f_val = validate_feedback(fb_df, "fb.csv", now_ts, rep_date)

    s_kpi = calculate_sales_kpis(s_val, rep_date, currency="INR")
    i_kpi = calculate_inventory_kpis(i_val, currency="INR")
    w_kpi = calculate_workforce_kpis(w_val, rep_date)
    f_kpi = calculate_feedback_kpis(f_val, rep_date)

    results: List[Dict[str, Any]] = []

    def add(tc_id: str, desc: str, cond: str, exp: str, act: str, passed: bool, expl: str) -> None:
        results.append(
            {
                "Test ID": tc_id,
                "Description": desc,
                "Input Condition": cond,
                "Expected Result": exp,
                "Actual Result": act,
                "Status": "PASS" if passed else "FAIL",
                "Explanation": expl,
            }
        )

    # TC01 - Total revenue
    add("TC01", "Total revenue", "2 valid sales rows (190 + 150) on current date", "340.00", f"{s_kpi.total_revenue:.2f}", s_kpi.total_revenue == 340.0, "Sums validated total_amount for reporting_date.")
    # TC02 - Units sold
    add("TC02", "Units sold", "Quantities 2 and 3 on current date", "5", str(s_kpi.total_units_sold), s_kpi.total_units_sold == 5, "Sums validated quantity column.")
    # TC03 - Average transaction value
    add("TC03", "Average transaction value", "340.00 / 2 unique transactions", "170.00", f"{s_kpi.average_transaction_value:.2f}", s_kpi.average_transaction_value == 170.0, "Divides total revenue by unique valid transaction_id count.")
    # TC04 - Revenue growth
    add("TC04", "Revenue growth", "Current 340.00 vs Previous 200.00", "+70.00%", f"{s_kpi.revenue_growth_pct:+.2f}%", s_kpi.revenue_growth_pct == 70.0, "((340 - 200) / 200) * 100 = 70.0%.")
    # TC05 - Low-stock detection
    add("TC05", "Low-stock detection", "1 low-stock (4 <= 10), 1 OOS (0), 1 healthy (30)", "1 low-stock & 1 out-of-stock", f"{i_kpi.low_stock_count} low-stock & {i_kpi.out_of_stock_count} out-of-stock", i_kpi.low_stock_count == 1 and i_kpi.out_of_stock_count == 1, "Detects available_stock <= reorder_level and separates stock == 0.")
    # TC06 - Attendance percentage
    add("TC06", "Attendance percentage", "2 Present, 1 Absent, 1 Unknown out of 4 scheduled", "50.00% (1 Absent, 1 Unknown)", f"{w_kpi.attendance_percentage:.2f}% ({w_kpi.absent_employees} Absent, {w_kpi.unknown_status_employees} Unknown)", w_kpi.attendance_percentage == 50.0 and w_kpi.absent_employees == 1 and w_kpi.unknown_status_employees == 1, "Computes (2/4)*100 and never classifies Unknown as Absent.")
    # TC07 - Average customer rating
    add("TC07", "Average customer rating", "Ratings [5, 4, 3, 2]", "3.50", f"{f_kpi.average_rating:.2f}", f_kpi.average_rating == 3.5, "Mean of validated customer_rating values.")
    # TC08 - Negative feedback percentage
    add("TC08", "Negative feedback percentage", "1 negative rating (<=2) out of 4 records", "25.00%", f"{f_kpi.negative_pct:.2f}%", f_kpi.negative_pct == 25.0, "1/4 * 100 = 25.0%.")

    # TC09 - Missing sales report
    b_tc09 = build_analytics_bundle({"sales": validate_sales(None, reporting_date=rep_date), "inventory": i_val, "staffing": w_val, "feedback": f_val}, rep_date)
    add("TC09", "Missing sales report", "sales_df = None", "sales.available=False, flagged in missing_feeds", f"available={b_tc09.sales.available}, missing={b_tc09.missing_feeds}", (not b_tc09.sales.available) and ("sales (Missing)" in b_tc09.missing_feeds), "Missing sales feed is flagged and revenue is not fabricated.")

    # TC10 - Missing inventory report
    b_tc10 = build_analytics_bundle({"sales": s_val, "inventory": validate_inventory(None, reporting_date=rep_date), "staffing": w_val, "feedback": f_val}, rep_date)
    add("TC10", "Missing inventory report", "inventory_df = None", "inventory.available=False, flagged in missing_feeds", f"available={b_tc10.inventory.available}, missing={b_tc10.missing_feeds}", (not b_tc10.inventory.available) and ("inventory (Missing)" in b_tc10.missing_feeds), "Missing inventory feed never assumes stock=0.")

    # TC11 - Missing staffing report
    b_tc11 = build_analytics_bundle({"sales": s_val, "inventory": i_val, "staffing": validate_staffing(None, reporting_date=rep_date), "feedback": f_val}, rep_date)
    add("TC11", "Missing staffing report", "staffing_df = None", "workforce.available=False, flagged in missing_feeds", f"available={b_tc11.workforce.available}, missing={b_tc11.missing_feeds}", (not b_tc11.workforce.available) and ("staffing (Missing)" in b_tc11.missing_feeds), "Missing staffing feed is surfaced explicitly.")

    # TC12 - Missing customer feedback
    b_tc12 = build_analytics_bundle({"sales": s_val, "inventory": i_val, "staffing": w_val, "feedback": validate_feedback(None, reporting_date=rep_date)}, rep_date)
    add("TC12", "Missing customer feedback", "feedback_df = None", "feedback.available=False, flagged in missing_feeds", f"available={b_tc12.feedback.available}, missing={b_tc12.missing_feeds}", (not b_tc12.feedback.available) and ("feedback (Missing)" in b_tc12.missing_feeds), "Missing feedback feed blocks sentiment assertions.")

    # TC13 - Multiple missing reports
    b_tc13 = build_analytics_bundle(
        {
            "sales": validate_sales(None, reporting_date=rep_date),
            "inventory": validate_inventory(None, reporting_date=rep_date),
            "staffing": validate_staffing(None, reporting_date=rep_date),
            "feedback": f_val,
        },
        rep_date,
    )
    add("TC13", "Multiple missing reports", "3 of 4 feeds missing", "reliability=INSUFFICIENT, can_conclude=False", f"reliability={b_tc13.reliability_status}, can_conclude={b_tc13.can_support_reliable_conclusion}", b_tc13.reliability_status == "INSUFFICIENT" and not b_tc13.can_support_reliable_conclusion, "System refuses reliable conclusions when multiple feeds are missing.")

    # TC14 - Empty source file
    empty_res = validate_sales(pd.DataFrame(), file_name="empty.csv", reporting_date=rep_date, is_empty_file=True)
    zero_row_res = validate_sales(sales_df.iloc[0:0], file_name="headers_only.csv", reporting_date=rep_date, is_empty_file=False)
    add("TC14", "Empty source file", "0-byte empty file vs header-only 0-row CSV", "Empty vs Valid (Zero Records)", f"{empty_res.metadata.status.value} vs {zero_row_res.metadata.status.value}", empty_res.metadata.status == SourceStatus.EMPTY and zero_row_res.metadata.status == SourceStatus.VALID_ZERO_RECORDS, "Properly distinguishes corrupt/empty files from valid zero-transaction days.")

    # TC15 - Stale source
    old_ts = (datetime.combine(today, datetime.min.time()) - timedelta(days=4)).strftime("%Y-%m-%d 10:00:00")
    stale_res = validate_inventory(_sample_inventory_df(old_ts), file_name="old_inv.csv", source_timestamp=old_ts, reporting_date=rep_date, stale_threshold_hours=36)
    add("TC15", "Stale source", "Inventory timestamp 4 days older than reporting date", "status=Stale", f"status={stale_res.metadata.status.value}", stale_res.metadata.status == SourceStatus.STALE, "Flags stale feeds exceeding freshness threshold.")

    # TC16 - Duplicate transactions
    dup_df = pd.concat([sales_df, sales_df.iloc[[0]]], ignore_index=True)
    dup_res = validate_sales(dup_df, "dup_sales.csv", now_ts, rep_date)
    dup_kpi = calculate_sales_kpis(dup_res, rep_date)
    add("TC16", "Duplicate transactions", "Duplicate TX-1 injected", "duplicate_records=1, revenue unchanged (340.00)", f"duplicates={dup_res.metadata.duplicate_records}, rev={dup_kpi.total_revenue:.2f}", dup_res.metadata.duplicate_records == 1 and dup_kpi.total_revenue == 340.0, "Rejects duplicate transaction_id without inflating revenue.")

    # TC17 - Invalid numbers
    bad_num_df = sales_df.copy()
    bad_num_df.loc[len(bad_num_df)] = {
        "transaction_id": "TX-BAD",
        "transaction_date": rep_date,
        "product_id": "SKU-1",
        "product_name": "Item A",
        "category": "Electronics",
        "quantity": -5,
        "unit_price": -10.0,
        "discount": 0.0,
        "total_amount": 50.0,
        "payment_method": "Card",
    }
    bad_res = validate_sales(bad_num_df, "bad_num.csv", now_ts, rep_date)
    add("TC17", "Invalid numbers", "Negative quantity (-5) & negative unit_price (-10)", "rejected_count=1, accepted revenue=340.00", f"rejected={bad_res.metadata.rejected_count}, rev={calculate_sales_kpis(bad_res, rep_date).total_revenue:.2f}", bad_res.metadata.rejected_count == 1 and calculate_sales_kpis(bad_res, rep_date).total_revenue == 340.0, "Negative numbers are quarantined in rejected_df, never silently deleted.")

    # TC18 - Missing dates
    bad_date_df = sales_df.copy()
    bad_date_df.loc[len(bad_date_df)] = {
        "transaction_id": "TX-NODATE",
        "transaction_date": "",
        "product_id": "SKU-1",
        "product_name": "Item A",
        "category": "Electronics",
        "quantity": 1,
        "unit_price": 100.0,
        "discount": 0.0,
        "total_amount": 100.0,
        "payment_method": "Card",
    }
    nodate_res = validate_sales(bad_date_df, "nodate.csv", now_ts, rep_date)
    add("TC18", "Missing dates", "Row with empty transaction_date", "rejected_count=1", f"rejected={nodate_res.metadata.rejected_count}", nodate_res.metadata.rejected_count == 1, "Records with missing/invalid dates are rejected and logged.")

    # TC19 - Previous-period data unavailable
    single_day_df = sales_df[sales_df["transaction_date"] == rep_date].copy()
    single_res = validate_sales(single_day_df, "single.csv", now_ts, rep_date)
    b_tc19 = build_analytics_bundle({"sales": single_res, "inventory": i_val, "staffing": w_val, "feedback": f_val}, rep_date, previous_snapshot=None)
    add("TC19", "Previous-period data unavailable", "Only current date present & no SQLite history", "comparable=False, revenue_growth_pct=None", f"comparable={b_tc19.comparison.comparable}, growth={b_tc19.sales.revenue_growth_pct}", (not b_tc19.comparison.comparable) and (b_tc19.sales.revenue_growth_pct is None), "Refuses to compute or claim growth without valid baseline.")

    # TC20 - Gemini API unavailable
    b_tc20 = build_analytics_bundle({"sales": s_val, "inventory": i_val, "staffing": w_val, "feedback": f_val}, rep_date)
    brief_tc20 = generate_daily_brief(b_tc20, api_key="", model_name="gemini-2.5-flash", offline_demo_mode=False)
    add("TC20", "Gemini API unavailable", "Empty API key with live mode requested", "Graceful fallback to offline_demo without crash", f"mode={brief_tc20.mode}, validation_passed={brief_tc20.validation_passed}", brief_tc20.mode == "offline_demo" and brief_tc20.validation_passed, "Falls back transparently to verified deterministic offline brief without claiming Gemini succeeded.")

    # TC21 - Indian Rupee (INR) formatting
    inr_a = format_currency(125000.0, "INR")
    inr_b = format_currency(1250000.0, "INR")
    inr_c = format_currency(950.0, "INR")
    add("TC21", "Indian currency formatting", "125000, 1250000, 950 in INR", "₹1,25,000.00 | ₹12,50,000.00 | ₹950.00", f"{inr_a} | {inr_b} | {inr_c}", inr_a == "₹1,25,000.00" and inr_b == "₹12,50,000.00" and inr_c == "₹950.00", "Applies Indian numbering system grouping at presentation layer.")

    # TC22 - Data Quality Score & Completeness %
    b_tc22 = build_analytics_bundle({"sales": dup_res, "inventory": i_val, "staffing": w_val, "feedback": f_val}, rep_date)
    add("TC22", "Data quality score calculation", "Sales has 3/4 valid (75%); other 3 feeds 100%", "Sales completeness 75.0%, overall < 100", f"Sales={dup_res.metadata.completeness_pct}%, Overall={b_tc22.data_quality_score}", dup_res.metadata.completeness_pct == 75.0 and b_tc22.data_quality_score < 100.0, "Deterministic completeness and quality score reflect rejected rows.")

    # TC23 - Sales velocity & days remaining
    three_day_sales = pd.concat(
        [
            sales_df,
            pd.DataFrame([
                {"transaction_id": "TX-D3", "transaction_date": (today - timedelta(days=2)).isoformat(), "product_id": "SKU-1", "product_name": "Item A", "category": "Electronics", "quantity": 2, "unit_price": 100.0, "discount": 0.0, "total_amount": 200.0, "payment_method": "UPI"},
            ]),
        ],
        ignore_index=True,
    )
    s3_val = validate_sales(three_day_sales, "s3.csv", now_ts, rep_date)
    inv_vel_on = calculate_inventory_kpis(i_val, currency="INR", sales_df=s3_val.accepted_df)
    inv_vel_off = calculate_inventory_kpis(i_val, currency="INR", sales_df=s_val.accepted_df)
    add("TC23", "Inventory velocity threshold", "3 sales days vs 2 sales days history", "velocity_available True (>=3d) vs False (<3d)", f"3d={inv_vel_on.sales_velocity_available}, 2d={inv_vel_off.sales_velocity_available}", inv_vel_on.sales_velocity_available and not inv_vel_off.sales_velocity_available, "Refuses demand/velocity projection with fewer than 3 days of history.")

    # TC24 - Workforce invalid check-in/check-out rejection
    bad_time_staff = staff_df.copy()
    bad_time_staff.loc[len(bad_time_staff)] = {
        "employee_id": "E99", "employee_name": "BadTime", "department": "Sales", "shift": "Morning",
        "scheduled_date": rep_date, "attendance_status": "Present", "check_in": "17:00", "check_out": "09:00", "hours_worked": 8,
    }
    bt_res = validate_staffing(bad_time_staff, "bt.csv", now_ts, rep_date)
    add("TC24", "Workforce check-in/out guard", "check_out (09:00) earlier than check_in (17:00)", "rejected_count=1", f"rejected={bt_res.metadata.rejected_count}", bt_res.metadata.rejected_count == 1, "Rejects impossible check-out before check-in timestamps.")

    # TC25 - Approval lifecycle & TC26 - Duplicate email prevention
    init_db()
    wf_log, wf_bundle, wf_brief, wf_vals, rpt_id = execute_daily_workflow(
        sources_input=None, reporting_date=rep_date, trigger_type="manual", settings=AppSettings(offline_demo_mode=True)
    )
    rpt_init = get_daily_report(rpt_id) if rpt_id else None
    ok_unapp, _ = send_approved_report_email(rpt_id or "", "mgr@example.com", "smtp.example.com", 587, "u@example.com", "pw")
    if rpt_id:
        update_report_approval(rpt_id, "APPROVED", "QA Evaluator", "Verified in TC25")
        mark_report_emailed(rpt_id, "mgr@example.com")
    rpt_done = get_daily_report(rpt_id) if rpt_id else None
    ok_dup, msg_dup = send_approved_report_email(rpt_id or "", "mgr@example.com", "smtp.example.com", 587, "u@example.com", "pw")
    add("TC25", "Approval lifecycle transition", "Generated report -> Approve -> Deliver", "PENDING_APPROVAL -> DELIVERED", f"{rpt_init['approval_status']} -> {rpt_done['approval_status']} (unapproved blocked={not ok_unapp})", bool(rpt_init and rpt_done and rpt_init["approval_status"] == "PENDING_APPROVAL" and rpt_done["approval_status"] == "DELIVERED" and not ok_unapp), "Enforces DRAFT/PENDING -> APPROVED -> DELIVERED transition.")
    add("TC26", "Duplicate email prevention", "Attempt second send on already-delivered report", "Blocked with duplicate delivery message", f"blocked={not ok_dup}", (not ok_dup) and ("duplicate" in msg_dup.lower()), "Prevents accidental duplicate report emails.")

    # TC27 - 8-Sheet Excel workbook export
    xlsx_bytes = export_daily_brief_excel_bytes(b_tc20, brief_tc20, validations={"sales": s_val, "inventory": i_val, "staffing": w_val, "feedback": f_val}, report_id=rpt_id)
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
    expected_sheets = {"Executive_Summary", "Sales", "Inventory", "Workforce", "Customer_Feedback", "Operational_Priorities", "Data_Quality", "Validation_Details"}
    add("TC27", "8-Sheet Excel export", "Generate workbook from validated bundle", "8 expected worksheets present", f"{len(wb.sheetnames)} sheets: {wb.sheetnames}", expected_sheets.issubset(set(wb.sheetnames)), "Exports all 8 structured worksheets with live Excel formulas.")

    # TC28 - Approval history auditability in SQLite
    appr_hist = list_report_approval_history(rpt_id) if rpt_id else []
    add("TC28", "SQLite approval audit history", "Query report_approval_history for generated report", ">= 3 lifecycle audit rows", f"{len(appr_hist)} rows", len(appr_hist) >= 3, "Persists immutable state transition trail in SQLite.")

    return results


def main() -> int:
    """CLI entrypoint to run TC01–TC28 and exit 0 on 100% pass."""
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))

    rows = run_all_validation_lab_tests()
    passed = sum(1 for r in rows if r["Status"] == "PASS")
    failed = len(rows) - passed
    for r in rows:
        print(f"[{r['Status']}] {r['Test ID']} — {r['Description']}: {r['Actual Result']}")
    print(f"\nSUMMARY: {passed}/{len(rows)} PASSED, {failed} FAILED")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    import sys

    raise SystemExit(main())
