"""Excel and CSV Export Generators for RETAILPULSE AI.

Creates an 8-worksheet Executive Excel workbook using formulas where appropriate:
1. Executive_Summary
2. Sales
3. Inventory
4. Workforce
5. Customer_Feedback
6. Operational_Priorities
7. Data_Quality
8. Validation_Details

Plus Validation Lab Test Sheet export (TC01–TC28).
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from core.formatting import get_currency_symbol
from core.models import AnalyticsBundle, StructuredAIBrief
from core.validator import ValidationResult


def _autosize_worksheet(ws: Any, currency: str = "INR", currency_cols: Optional[set[str]] = None) -> None:
    """Apply readable column widths and currency number formatting on openpyxl sheets."""
    sym = get_currency_symbol(currency).strip()
    num_fmt = f'"{sym}"#,##0.00'
    header_map: Dict[int, str] = {}
    for col_idx in range(1, ws.max_column + 1):
        val = ws.cell(row=1, column=col_idx).value
        header_map[col_idx] = str(val or "").strip().lower()

    for col in ws.columns:
        col_letter = col[0].column_letter
        col_idx = col[0].column
        hdr = header_map.get(col_idx, "")
        max_len = 10
        for row_i, cell in enumerate(col, start=1):
            text = str(cell.value or "")
            if text.startswith("="):
                max_len = max(max_len, 14)
            else:
                max_len = max(max_len, min(len(text), 48))
            if row_i > 1 and currency_cols and hdr in currency_cols:
                if isinstance(cell.value, (int, float)) or (isinstance(cell.value, str) and cell.value.startswith("=")):
                    cell.number_format = num_fmt
        ws.column_dimensions[col_letter].width = max_len + 4


def export_daily_brief_csv_bytes(bundle: AnalyticsBundle) -> bytes:
    """Export core daily KPIs and source statuses as a clean CSV."""
    rows = [
        {"section": "Meta", "metric": "reporting_date", "value": bundle.reporting_date},
        {"section": "Meta", "metric": "reporting_period", "value": bundle.reporting_period},
        {"section": "Meta", "metric": "currency", "value": bundle.currency},
        {"section": "Meta", "metric": "reliability_status", "value": bundle.reliability_status},
        {"section": "Meta", "metric": "data_quality_score", "value": bundle.data_quality_score},
        {"section": "Meta", "metric": "is_synthetic_demo", "value": bundle.is_synthetic_demo},
        {"section": "Sales", "metric": "gross_revenue", "value": bundle.sales.gross_revenue},
        {"section": "Sales", "metric": "total_discounts", "value": bundle.sales.total_discounts},
        {"section": "Sales", "metric": "net_revenue", "value": bundle.sales.total_revenue},
        {"section": "Sales", "metric": "revenue_growth_pct", "value": bundle.sales.revenue_growth_pct},
        {"section": "Sales", "metric": "total_units_sold", "value": bundle.sales.total_units_sold},
        {"section": "Sales", "metric": "total_transactions", "value": bundle.sales.total_transactions},
        {"section": "Sales", "metric": "average_transaction_value", "value": bundle.sales.average_transaction_value},
        {"section": "Inventory", "metric": "total_skus", "value": bundle.inventory.total_skus},
        {"section": "Inventory", "metric": "total_stock_valuation", "value": bundle.inventory.total_stock_valuation},
        {"section": "Inventory", "metric": "low_stock_count", "value": bundle.inventory.low_stock_count},
        {"section": "Inventory", "metric": "out_of_stock_count", "value": bundle.inventory.out_of_stock_count},
        {"section": "Workforce", "metric": "scheduled_employees", "value": bundle.workforce.scheduled_employees},
        {"section": "Workforce", "metric": "present_employees", "value": bundle.workforce.present_employees},
        {"section": "Workforce", "metric": "absent_employees", "value": bundle.workforce.absent_employees},
        {"section": "Workforce", "metric": "attendance_percentage", "value": bundle.workforce.attendance_percentage},
        {"section": "Feedback", "metric": "total_feedback", "value": bundle.feedback.total_feedback},
        {"section": "Feedback", "metric": "average_rating", "value": bundle.feedback.average_rating},
        {"section": "Feedback", "metric": "negative_pct", "value": bundle.feedback.negative_pct},
    ]
    return pd.DataFrame(rows).to_csv(index=False).encode("utf-8")


def export_daily_brief_excel_bytes(
    bundle: AnalyticsBundle,
    brief: StructuredAIBrief,
    validations: Optional[Dict[str, ValidationResult]] = None,
    report_id: Optional[str] = None,
) -> bytes:
    """Create the 8-worksheet Excel workbook with Excel formulas."""
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        # 1. Executive_Summary
        exec_rows = [
            ("Report ID", report_id or "SNAPSHOT"),
            ("Reporting Date", bundle.reporting_date),
            ("Reporting Period", bundle.reporting_period),
            ("Currency", bundle.currency),
            ("Reliability Classification", bundle.reliability_status),
            ("Data Quality Score", bundle.data_quality_score),
            ("Synthetic Demo Data", bundle.is_synthetic_demo),
            ("AI Mode", brief.mode),
            ("Model Used", brief.model_used),
            ("Gross Revenue", bundle.sales.gross_revenue),
            ("Total Discounts", bundle.sales.total_discounts),
            ("Net Revenue", bundle.sales.total_revenue),
            ("Revenue Growth (%)", bundle.sales.revenue_growth_pct),
            ("Units Sold", bundle.sales.total_units_sold),
            ("Total Transactions", bundle.sales.total_transactions),
            ("Average Transaction Value", bundle.sales.average_transaction_value),
            ("Inventory Valuation", bundle.inventory.total_stock_valuation),
            ("Out-of-Stock SKUs", bundle.inventory.out_of_stock_count),
            ("Low-Stock SKUs", bundle.inventory.low_stock_count),
            ("Attendance (%)", bundle.workforce.attendance_percentage),
            ("Average Customer Rating", bundle.feedback.average_rating),
            ("Negative Feedback (%)", bundle.feedback.negative_pct),
            ("Executive Summary", brief.executive_summary),
        ]
        pd.DataFrame(exec_rows, columns=["Field", "Value"]).to_excel(
            writer, sheet_name="Executive_Summary", index=False
        )

        # 2. Sales
        sales_prods = pd.DataFrame(bundle.sales.revenue_by_product or [])
        if sales_prods.empty:
            sales_prods = pd.DataFrame([{"product_id": "N/A", "product_name": "No sales records", "category": "", "revenue": 0.0, "units": 0, "transactions": 0}])
        sales_prods.to_excel(writer, sheet_name="Sales", index=False)
        ws_sales = writer.sheets["Sales"]
        last_s_row = len(sales_prods) + 1
        ws_sales[f"A{last_s_row + 1}"] = "TOTAL (FORMULA)"
        ws_sales[f"D{last_s_row + 1}"] = f"=SUM(D2:D{last_s_row})"
        ws_sales[f"E{last_s_row + 1}"] = f"=SUM(E2:E{last_s_row})"
        ws_sales[f"F{last_s_row + 1}"] = f"=SUM(F2:F{last_s_row})"

        # 3. Inventory
        inv_items = bundle.inventory.replenishment_requirements + [
            h for h in bundle.inventory.healthy_stock_products
        ]
        inv_df = pd.DataFrame(inv_items) if inv_items else pd.DataFrame(
            [{"product_id": "N/A", "product_name": "No inventory records", "category": "", "available_stock": 0, "reorder_level": 0, "maximum_stock": 0, "unit_cost": 0.0, "stock_value": 0.0, "replenish_qty": 0, "est_replenish_cost": 0.0, "urgency": ""}]
        )
        inv_df.to_excel(writer, sheet_name="Inventory", index=False)
        ws_inv = writer.sheets["Inventory"]
        last_i_row = len(inv_df) + 1
        ws_inv[f"A{last_i_row + 1}"] = "TOTAL (FORMULA)"
        if "available_stock" in inv_df.columns:
            col_avail = inv_df.columns.get_loc("available_stock") + 1
            col_letter_a = chr(64 + col_avail)
            ws_inv[f"{col_letter_a}{last_i_row + 1}"] = f"=SUM({col_letter_a}2:{col_letter_a}{last_i_row})"
        if "stock_value" in inv_df.columns:
            col_val = inv_df.columns.get_loc("stock_value") + 1
            col_letter_v = chr(64 + col_val)
            ws_inv[f"{col_letter_v}{last_i_row + 1}"] = f"=SUM({col_letter_v}2:{col_letter_v}{last_i_row})"

        # 4. Workforce
        wf_df = pd.DataFrame(bundle.workforce.attendance_by_shift or [])
        if wf_df.empty:
            wf_df = pd.DataFrame([{"shift": "N/A", "scheduled": 0, "present": 0, "absent": 0, "unknown": 0, "attendance_pct": 0.0}])
        wf_df.to_excel(writer, sheet_name="Workforce", index=False)
        ws_wf = writer.sheets["Workforce"]
        last_w_row = len(wf_df) + 1
        ws_wf[f"A{last_w_row + 1}"] = "TOTAL (FORMULA)"
        ws_wf[f"B{last_w_row + 1}"] = f"=SUM(B2:B{last_w_row})"
        ws_wf[f"C{last_w_row + 1}"] = f"=SUM(C2:C{last_w_row})"
        ws_wf[f"D{last_w_row + 1}"] = f"=SUM(D2:D{last_w_row})"
        ws_wf[f"E{last_w_row + 1}"] = f"=SUM(E2:E{last_w_row})"
        ws_wf[f"F{last_w_row + 1}"] = f"=IF(B{last_w_row + 1}>0, ROUND((C{last_w_row + 1}/B{last_w_row + 1})*100, 2), 0)"

        # 5. Customer_Feedback
        fb_rows = bundle.feedback.common_complaint_themes or [{"theme": "None", "count": 0, "feedback_ids": []}]
        fb_df = pd.DataFrame(
            [{"theme": r["theme"], "count": r["count"], "feedback_ids": ", ".join(r.get("feedback_ids", []))} for r in fb_rows]
        )
        fb_df.to_excel(writer, sheet_name="Customer_Feedback", index=False)

        # 6. Operational_Priorities
        prio_rows = [a.model_dump() for a in brief.priority_actions] or [{"priority": 0, "domain": "None", "issue": "None", "action": "No actions required", "evidence": "", "expected_impact": "", "limitation": ""}]
        pd.DataFrame(prio_rows).to_excel(writer, sheet_name="Operational_Priorities", index=False)

        # 7. Data_Quality
        dq_rows = [
            {
                "source_name": name,
                "reliability_classification": m.reliability_classification.value,
                "status": m.status.value,
                "completeness_pct": m.completeness_pct,
                "data_quality_score": m.data_quality_score,
                "file_name": m.file_name,
                "record_count": m.record_count,
                "accepted_count": m.accepted_count,
                "rejected_count": m.rejected_count,
                "duplicate_records": m.duplicate_records,
                "source_timestamp": m.source_timestamp,
                "warnings": "; ".join(m.warnings),
                "errors": "; ".join(m.errors),
            }
            for name, m in bundle.sources.items()
        ]
        dq_df = pd.DataFrame(dq_rows)
        dq_df.to_excel(writer, sheet_name="Data_Quality", index=False)
        ws_dq = writer.sheets["Data_Quality"]
        last_d_row = len(dq_df) + 1
        ws_dq[f"A{last_d_row + 1}"] = "OVERALL AVERAGE SCORE"
        ws_dq[f"E{last_d_row + 1}"] = f"=ROUND(AVERAGE(E2:E{last_d_row}), 2)"

        # 8. Validation_Details
        rej_all: List[Dict[str, Any]] = []
        if validations:
            for sname, vres in validations.items():
                if not vres.rejected_df.empty:
                    for row_d in vres.rejected_df.to_dict(orient="records"):
                        rej_all.append({"source": sname, **row_d})
        if not rej_all:
            rej_all = [{"source": "ALL", "status": "No rejected records in current snapshot."}]
        pd.DataFrame(rej_all).to_excel(writer, sheet_name="Validation_Details", index=False)

        # Auto-size columns & apply currency formatting across all 8 worksheets
        _autosize_worksheet(writer.sheets["Executive_Summary"], bundle.currency)
        _autosize_worksheet(writer.sheets["Sales"], bundle.currency, {"revenue"})
        _autosize_worksheet(writer.sheets["Inventory"], bundle.currency, {"unit_cost", "stock_value", "est_replenish_cost"})
        _autosize_worksheet(writer.sheets["Workforce"], bundle.currency)
        _autosize_worksheet(writer.sheets["Customer_Feedback"], bundle.currency)
        _autosize_worksheet(writer.sheets["Operational_Priorities"], bundle.currency)
        _autosize_worksheet(writer.sheets["Data_Quality"], bundle.currency)
        _autosize_worksheet(writer.sheets["Validation_Details"], bundle.currency)

    return buf.getvalue()


def export_validation_lab_excel(
    test_results: List[Dict[str, Any]],
    output_path: Optional[Path] = None,
) -> bytes:
    """Export Validation Lab TC01–TC28 results to an Excel test sheet."""
    df = pd.DataFrame(test_results)
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Validation_Test_Cases", index=False)
        summary_df = pd.DataFrame(
            [
                {
                    "total_tests": len(test_results),
                    "passed": sum(1 for r in test_results if r.get("Status") == "PASS"),
                    "failed": sum(1 for r in test_results if r.get("Status") != "PASS"),
                }
            ]
        )
        summary_df.to_excel(writer, sheet_name="Summary", index=False)

    raw_bytes = buf.getvalue()
    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(raw_bytes)
    return raw_bytes
