"""Programmatic Business Analytics Engine for RETAILPULSE AI.

All numerical KPIs are calculated exclusively in Python/Pandas/NumPy.
Preserves raw numeric precision internally; currency formatting is applied
only at presentation layers. Handles refunds, discounts, zero-value orders,
sales velocity, days-of-inventory remaining (only when >= 3 valid days exist),
and deterministic overall data quality scoring.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from core.comparison import compare_periods
from core.models import (
    AnalyticsBundle,
    FeedbackKPIs,
    InventoryKPIs,
    OperationalException,
    ReliabilityClassification,
    SalesKPIs,
    SourceMetadata,
    SourceStatus,
    WorkforceKPIs,
)
from core.validator import ValidationResult

THEME_KEYWORDS: Dict[str, List[str]] = {
    "Delivery delays": ["delivery", "shipping", "late", "delay", "delayed", "courier", "tracking", "arrived"],
    "Staff behaviour": ["staff", "cashier", "rude", "helpful", "friendly", "employee", "overwhelmed", "service"],
    "Product availability": ["out of stock", "stock", "unavailable", "sold out", "empty shelf", "restock"],
    "Product quality": ["quality", "broken", "defective", "packaging", "works", "solid", "exceeded"],
    "Pricing": ["price", "pricing", "expensive", "steep", "cheap", "value", "fair", "overpriced"],
    "Customer support": ["support", "refund", "return", "vague", "response", "helpdesk", "desk"],
}


def _round2(val: Optional[float]) -> Optional[float]:
    if val is None or (isinstance(val, float) and np.isnan(val)):
        return None
    d = Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return float(d)


def _dec_sum(series: pd.Series) -> float:
    total = Decimal("0.00")
    for val in series.dropna():
        total += Decimal(str(val))
    return float(total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _safe_div(num: float, den: float) -> Optional[float]:
    if den == 0 or np.isnan(den) or np.isnan(num):
        return None
    return float((Decimal(str(num)) / Decimal(str(den))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def calculate_sales_kpis(
    validation: ValidationResult,
    reporting_date: str,
    currency: str = "INR",
    period_start_date: Optional[str] = None,
) -> SalesKPIs:
    """Compute sales KPIs from validated sales records."""
    meta = validation.metadata
    if not meta.is_usable_for_kpi:
        return SalesKPIs(
            available=False,
            reliable=False,
            currency=currency,
            data_notes=[f"Sales feed unavailable ({meta.status.value})."],
        )

    df = validation.accepted_df
    notes: List[str] = list(meta.warnings)

    if df.empty:
        return SalesKPIs(
            available=True,
            reliable=meta.is_fully_reliable,
            currency=currency,
            gross_revenue=0.0,
            total_discounts=0.0,
            total_revenue=0.0,
            total_units_sold=0,
            total_transactions=0,
            average_transaction_value=None,
            average_selling_price=None,
            revenue_growth_pct=None,
            previous_revenue=None,
            data_notes=notes + ["Zero valid sales transactions available."],
        )

    # Multi-day trend across all valid dates (optionally filtered by period_start_date..reporting_date)
    trend_source = df
    if period_start_date:
        trend_source = df[
            (df["transaction_date_parsed"] >= period_start_date)
            & (df["transaction_date_parsed"] <= reporting_date)
        ]
        if trend_source.empty:
            trend_source = df

    daily_df = (
        trend_source.groupby("transaction_date_parsed", as_index=False)
        .agg(
            revenue=("total_amount", "sum"),
            units=("quantity", "sum"),
            transactions=("transaction_id", "nunique"),
        )
        .sort_values("transaction_date_parsed")
    )
    daily_trend = [
        {
            "date": str(r["transaction_date_parsed"]),
            "revenue": round(float(r["revenue"]), 2),
            "units": int(r["units"]),
            "transactions": int(r["transactions"]),
        }
        for _, r in daily_df.iterrows()
    ]

    weekly_summary = {
        "days_covered": int(len(daily_trend)),
        "total_revenue": round(float(trend_source["total_amount"].sum()), 2),
        "total_units": int(trend_source["quantity"].sum()),
        "total_transactions": int(trend_source["transaction_id"].nunique()),
        "avg_daily_revenue": round(float(daily_df["revenue"].mean()), 2) if not daily_df.empty else 0.0,
    }

    day_df = df[df["transaction_date_parsed"] == reporting_date]
    if day_df.empty:
        notes.append(f"No validated sales transactions match reporting date {reporting_date}.")
        return SalesKPIs(
            available=True,
            reliable=False,
            currency=currency,
            gross_revenue=0.0,
            total_discounts=0.0,
            total_revenue=0.0,
            total_units_sold=0,
            total_transactions=0,
            average_transaction_value=None,
            average_selling_price=None,
            revenue_growth_pct=None,
            previous_revenue=None,
            daily_revenue_trend=daily_trend,
            weekly_revenue_summary=weekly_summary,
            data_notes=notes,
        )

    is_refund_mask = (
        day_df["transaction_type_norm"].isin({"Refund", "Return", "Cancellation", "Cancelled"})
        if "transaction_type_norm" in day_df.columns
        else pd.Series(False, index=day_df.index)
    )
    sales_only = day_df[~is_refund_mask]
    refund_only = day_df[is_refund_mask]

    gross_rev = _dec_sum(sales_only["quantity"].astype(float) * sales_only["unit_price"].astype(float))
    total_disc = _dec_sum(sales_only["discount"])
    refund_cnt = int(refund_only["transaction_id"].nunique()) if not refund_only.empty else 0
    refund_amt = _dec_sum(refund_only["total_amount"].abs()) if not refund_only.empty else 0.0
    net_rev = _dec_sum(day_df["total_amount"])
    zero_val_tx = int((day_df["total_amount"] == 0).sum())

    total_units = int(day_df["quantity"].sum())
    total_tx = int(day_df["transaction_id"].nunique())
    atv = _safe_div(net_rev, total_tx)
    asp = _safe_div(net_rev, total_units)

    prev_date_str = (datetime.strptime(reporting_date, "%Y-%m-%d").date() - timedelta(days=1)).isoformat()
    all_daily = (
        df.groupby("transaction_date_parsed", as_index=False)
        .agg(revenue=("total_amount", "sum"))
    )
    prev_rows = all_daily[all_daily["transaction_date_parsed"] == prev_date_str]
    prev_rev: Optional[float] = None
    growth_pct: Optional[float] = None
    if not prev_rows.empty:
        prev_rev = round(float(prev_rows.iloc[0]["revenue"]), 2)
        if prev_rev > 0:
            growth_pct = round(((net_rev - prev_rev) / prev_rev) * 100.0, 2)
        else:
            notes.append("Previous-day revenue is 0; revenue growth percentage cannot be computed (zero denominator).")
    else:
        notes.append(f"No in-file transactions found for previous day ({prev_date_str}).")

    cat_series = day_df.groupby("category")["total_amount"].sum().sort_values(ascending=False)
    rev_by_cat = {str(k): round(float(v), 2) for k, v in cat_series.items()}

    prod_df = (
        day_df.groupby(["product_id", "product_name", "category"], as_index=False)
        .agg(
            revenue=("total_amount", "sum"),
            units=("quantity", "sum"),
            transactions=("transaction_id", "nunique"),
        )
        .sort_values("revenue", ascending=False)
    )
    rev_by_prod = [
        {
            "product_id": str(r["product_id"]),
            "product_name": str(r["product_name"]),
            "category": str(r["category"]),
            "revenue": round(float(r["revenue"]), 2),
            "units": int(r["units"]),
            "transactions": int(r["transactions"]),
        }
        for _, r in prod_df.iterrows()
    ]

    best_selling = sorted(rev_by_prod, key=lambda x: (x["revenue"], x["units"]), reverse=True)[:5]
    lowest_performing = sorted(rev_by_prod, key=lambda x: (x["revenue"], x["units"]))[:5]

    pm_df = (
        day_df.groupby("payment_method", as_index=False)
        .agg(revenue=("total_amount", "sum"), transactions=("transaction_id", "nunique"))
        .sort_values("revenue", ascending=False)
    )
    pm_dist = {
        str(r["payment_method"]): {
            "revenue": round(float(r["revenue"]), 2),
            "transactions": int(r["transactions"]),
            "share_pct": round((float(r["revenue"]) / net_rev) * 100.0, 2) if net_rev > 0 else 0.0,
        }
        for _, r in pm_df.iterrows()
    }

    return SalesKPIs(
        available=True,
        reliable=meta.is_fully_reliable,
        currency=currency,
        gross_revenue=gross_rev,
        total_discounts=total_disc,
        total_revenue=net_rev,
        refund_count=refund_cnt,
        refund_amount=refund_amt,
        zero_value_transactions=zero_val_tx,
        total_units_sold=total_units,
        total_transactions=total_tx,
        average_transaction_value=atv,
        average_selling_price=asp,
        revenue_growth_pct=growth_pct,
        previous_revenue=prev_rev,
        revenue_by_category=rev_by_cat,
        revenue_by_product=rev_by_prod,
        daily_revenue_trend=daily_trend,
        weekly_revenue_summary=weekly_summary,
        best_selling_products=best_selling,
        lowest_performing_products=lowest_performing,
        payment_method_distribution=pm_dist,
        data_notes=notes,
    )


def calculate_inventory_kpis(
    validation: ValidationResult,
    currency: str = "INR",
    sales_df: Optional[pd.DataFrame] = None,
) -> InventoryKPIs:
    """Compute inventory KPIs, valuation, velocity (when >=3 days history exist), and excess risk."""
    meta = validation.metadata
    if not meta.is_usable_for_kpi:
        return InventoryKPIs(
            available=False,
            reliable=False,
            currency=currency,
            data_notes=[f"Inventory feed unavailable ({meta.status.value})."],
        )

    df = validation.accepted_df
    notes: List[str] = list(meta.warnings)
    if df.empty:
        return InventoryKPIs(
            available=True,
            reliable=meta.is_fully_reliable,
            currency=currency,
            total_skus=0,
            total_units_on_hand=0,
            total_stock_valuation=0.0,
            healthy_stock_count=0,
            low_stock_count=0,
            out_of_stock_count=0,
            stale_records_count=0,
            stock_availability_pct=None,
            data_notes=notes + ["Inventory feed contains zero valid SKUs."],
        )

    # Compute sales velocity ONLY if >= 3 distinct valid sales dates exist
    velocity_map: Dict[str, float] = {}
    sales_days = 0
    velocity_available = False
    if sales_df is not None and not sales_df.empty and "transaction_date_parsed" in sales_df.columns:
        sales_days = int(sales_df["transaction_date_parsed"].nunique())
        if sales_days >= 3:
            velocity_available = True
            units_by_sku = sales_df.groupby("product_id")["quantity"].sum()
            for pid_val, total_u in units_by_sku.items():
                velocity_map[str(pid_val)] = round(float(total_u) / sales_days, 2)
        else:
            notes.append(
                f"Sales velocity & days-remaining skipped: only {sales_days} day(s) of sales history available (minimum 3 required)."
            )
    else:
        notes.append("Sales velocity unavailable without validated multi-day sales history.")

    total_skus = int(len(df))
    total_units = int(df["available_stock"].sum())
    total_val = _dec_sum(df["available_stock"].astype(float) * df["unit_cost"].astype(float))

    # Compute inventory turnover when >= 3 days of sales history exist
    inv_turnover: Optional[float] = None
    if velocity_available and total_units > 0 and sales_df is not None and not sales_df.empty:
        total_units_period = int(sales_df["quantity"].sum())
        inv_turnover = round(float(total_units_period) / float(total_units), 2)

    oos_df = df[df["available_stock"] == 0]
    low_df = df[(df["available_stock"] > 0) & (df["available_stock"] <= df["reorder_level"])]
    healthy_df = df[df["available_stock"] > df["reorder_level"]]
    stale_df = df[df["is_stale_record"]] if "is_stale_record" in df.columns else df.iloc[0:0]

    def _row_to_inv(r: pd.Series) -> Dict[str, Any]:
        pid = str(r["product_id"])
        avail = int(r["available_stock"])
        max_s = int(r["maximum_stock"])
        reord = int(r["reorder_level"])
        unit_cost = float(r["unit_cost"])
        replenish = max(0, max_s - avail)
        vel = velocity_map.get(pid) if velocity_available else None
        days_rem = round(avail / vel, 1) if (vel is not None and vel > 0) else None
        if avail == 0:
            urgency = "CRITICAL (OOS)"
        elif avail <= reord or (days_rem is not None and days_rem <= 5.0):
            urgency = "HIGH"
        elif days_rem is not None and days_rem <= 10.0:
            urgency = "MEDIUM"
        else:
            urgency = "NORMAL"

        return {
            "product_id": pid,
            "product_name": str(r["product_name"]),
            "category": str(r["category"]),
            "available_stock": avail,
            "reorder_level": reord,
            "maximum_stock": max_s,
            "unit_cost": round(unit_cost, 2),
            "stock_value": round(avail * unit_cost, 2),
            "replenish_qty": replenish,
            "est_replenish_cost": round(replenish * unit_cost, 2),
            "daily_velocity": vel,
            "days_remaining": days_rem,
            "urgency": urgency,
            "last_updated": str(r["last_updated"]),
        }

    oos_list = [_row_to_inv(r) for _, r in oos_df.iterrows()]
    low_list = [_row_to_inv(r) for _, r in low_df.iterrows()]
    healthy_list = [_row_to_inv(r) for _, r in healthy_df.iterrows()]
    stale_list = [_row_to_inv(r) for _, r in stale_df.iterrows()]

    excess_list = [
        item for item in healthy_list
        if item["available_stock"] >= 0.9 * item["maximum_stock"]
        and (item["daily_velocity"] is None or item["daily_velocity"] <= 1.0)
    ]

    need_replenish = df[df["available_stock"] <= df["reorder_level"]].sort_values("available_stock")
    replenish_list = [_row_to_inv(r) for _, r in need_replenish.iterrows()]

    cat_stock = df.groupby("category")["available_stock"].sum().sort_values(ascending=False)
    stock_by_cat = {str(k): int(v) for k, v in cat_stock.items()}

    in_stock_skus = total_skus - len(oos_list)
    avail_pct = round((in_stock_skus / total_skus) * 100.0, 2) if total_skus > 0 else None

    return InventoryKPIs(
        available=True,
        reliable=meta.is_fully_reliable,
        currency=currency,
        total_skus=total_skus,
        total_units_on_hand=total_units,
        total_stock_valuation=total_val,
        healthy_stock_count=len(healthy_list),
        low_stock_count=len(low_list),
        out_of_stock_count=len(oos_list),
        stale_records_count=len(stale_list),
        stock_availability_pct=avail_pct,
        inventory_turnover=inv_turnover,
        sales_velocity_available=velocity_available,
        sales_history_days=sales_days,
        low_stock_products=low_list,
        out_of_stock_products=oos_list,
        healthy_stock_products=healthy_list,
        excess_inventory_products=excess_list,
        replenishment_requirements=replenish_list,
        stock_by_category=stock_by_cat,
        stale_products=stale_list,
        data_notes=notes,
    )


def calculate_workforce_kpis(
    validation: ValidationResult,
    reporting_date: str,
    expected_shift_minimums: Optional[Dict[str, int]] = None,
) -> WorkforceKPIs:
    """Compute workforce attendance KPIs from validated staffing records."""
    meta = validation.metadata
    if not meta.is_usable_for_kpi:
        return WorkforceKPIs(
            available=False,
            reliable=False,
            data_notes=[f"Workforce feed unavailable ({meta.status.value})."],
        )

    df = validation.accepted_df
    notes: List[str] = list(meta.warnings)
    if df.empty:
        return WorkforceKPIs(
            available=True,
            reliable=meta.is_fully_reliable,
            scheduled_employees=0,
            present_employees=0,
            absent_employees=0,
            unknown_status_employees=0,
            attendance_percentage=None,
            total_hours_worked=0.0,
            data_notes=notes + ["Zero valid staffing records available."],
        )

    day_df = df[df["scheduled_date_parsed"] == reporting_date]
    if day_df.empty:
        notes.append(f"No validated staffing schedule rows match reporting date {reporting_date}.")
        return WorkforceKPIs(
            available=True,
            reliable=False,
            scheduled_employees=0,
            present_employees=0,
            absent_employees=0,
            unknown_status_employees=0,
            attendance_percentage=None,
            total_hours_worked=0.0,
            data_notes=notes,
        )

    scheduled = int(len(day_df))
    present_mask = day_df["attendance_status_norm"].isin({"Present", "Late", "Half-Day"})
    absent_mask = day_df["attendance_status_norm"] == "Absent"
    unknown_mask = day_df["attendance_status_norm"] == "Unknown"

    present = int(present_mask.sum())
    absent = int(absent_mask.sum())
    unknown = int(unknown_mask.sum())
    att_pct = round((present / scheduled) * 100.0, 2) if scheduled > 0 else None
    total_hours = round(float(day_df["hours_worked_num"].sum()), 2)

    by_shift: List[Dict[str, Any]] = []
    shift_exceptions: List[Dict[str, Any]] = []
    for shift_name, grp in day_df.groupby("shift"):
        s_sched = int(len(grp))
        s_pres = int(grp["attendance_status_norm"].isin({"Present", "Late", "Half-Day"}).sum())
        s_abs = int((grp["attendance_status_norm"] == "Absent").sum())
        s_unk = int((grp["attendance_status_norm"] == "Unknown").sum())
        s_pct = round((s_pres / s_sched) * 100.0, 2) if s_sched > 0 else None
        by_shift.append(
            {
                "shift": str(shift_name),
                "scheduled": s_sched,
                "present": s_pres,
                "absent": s_abs,
                "unknown": s_unk,
                "attendance_pct": s_pct,
            }
        )
        if expected_shift_minimums and str(shift_name) in expected_shift_minimums:
            req = expected_shift_minimums[str(shift_name)]
            if s_pres < req:
                shift_exceptions.append(
                    {
                        "shift": str(shift_name),
                        "present": s_pres,
                        "required": req,
                        "shortfall": req - s_pres,
                    }
                )

    if not expected_shift_minimums:
        notes.append(
            "Expected shift headcount minimums were not configured; staffing shortage threshold checks are skipped."
        )

    by_dept: List[Dict[str, Any]] = []
    for dept_name, grp in day_df.groupby("department"):
        d_sched = int(len(grp))
        d_pres = int(grp["attendance_status_norm"].isin({"Present", "Late", "Half-Day"}).sum())
        d_abs = int((grp["attendance_status_norm"] == "Absent").sum())
        d_unk = int((grp["attendance_status_norm"] == "Unknown").sum())
        d_pct = round((d_pres / d_sched) * 100.0, 2) if d_sched > 0 else None
        by_dept.append(
            {
                "department": str(dept_name),
                "scheduled": d_sched,
                "present": d_pres,
                "absent": d_abs,
                "unknown": d_unk,
                "attendance_pct": d_pct,
            }
        )

    missing_att = [
        {
            "employee_id": str(r["employee_id"]),
            "employee_name": str(r["employee_name"]),
            "department": str(r["department"]),
            "shift": str(r["shift"]),
            "status": str(r["attendance_status_norm"]),
        }
        for _, r in day_df[unknown_mask].iterrows()
    ]

    return WorkforceKPIs(
        available=True,
        reliable=meta.is_fully_reliable,
        scheduled_employees=scheduled,
        present_employees=present,
        absent_employees=absent,
        unknown_status_employees=unknown,
        attendance_percentage=att_pct,
        total_hours_worked=total_hours,
        attendance_by_shift=by_shift,
        attendance_by_department=by_dept,
        missing_attendance_records=missing_att,
        shift_coverage_exceptions=shift_exceptions,
        data_notes=notes,
    )


def _detect_themes(text: str) -> List[str]:
    lower = text.lower()
    matched = [
        theme
        for theme, kws in THEME_KEYWORDS.items()
        if any(kw in lower for kw in kws)
    ]
    return matched if matched else ["General experience"]


def _classify_rating_sentiment(rating: float) -> str:
    if rating >= 4.0:
        return "Positive"
    if rating == 3.0:
        return "Neutral"
    return "Negative"


def calculate_feedback_kpis(
    validation: ValidationResult,
    reporting_date: str,
    ai_classifications: Optional[Dict[str, Dict[str, Any]]] = None,
) -> FeedbackKPIs:
    """Compute customer feedback KPIs and separated product/delivery/service complaint themes."""
    meta = validation.metadata
    if not meta.is_usable_for_kpi:
        return FeedbackKPIs(
            available=False,
            reliable=False,
            data_notes=[f"Customer feedback feed unavailable ({meta.status.value})."],
        )

    df = validation.accepted_df
    notes: List[str] = list(meta.warnings)
    if df.empty:
        return FeedbackKPIs(
            available=True,
            reliable=meta.is_fully_reliable,
            total_feedback=0,
            average_rating=None,
            data_notes=notes + ["Zero valid customer feedback records available."],
        )

    day_df = df[df["feedback_date_parsed"] == reporting_date]
    if day_df.empty:
        notes.append(f"No validated customer feedback records match reporting date {reporting_date}.")
        return FeedbackKPIs(
            available=True,
            reliable=False,
            total_feedback=0,
            average_rating=None,
            data_notes=notes,
        )

    total = int(len(day_df))
    avg_rating = round(float(day_df["customer_rating"].mean()), 2)

    sentiments: List[str] = []
    themes_per_row: List[List[str]] = []
    used_ai = False
    for _, r in day_df.iterrows():
        fid = str(r["feedback_id"])
        if ai_classifications and fid in ai_classifications:
            used_ai = True
            sent = ai_classifications[fid].get("sentiment", _classify_rating_sentiment(float(r["customer_rating"])))
            thms = ai_classifications[fid].get("themes") or _detect_themes(str(r["feedback_text"]))
        else:
            sent = _classify_rating_sentiment(float(r["customer_rating"]))
            thms = _detect_themes(str(r["feedback_text"]))
        sentiments.append(sent)
        themes_per_row.append(thms)

    pos = sum(1 for s in sentiments if s == "Positive")
    neu = sum(1 for s in sentiments if s == "Neutral")
    neg = sum(1 for s in sentiments if s == "Negative")

    pos_pct = round((pos / total) * 100.0, 2) if total > 0 else None
    neu_pct = round((neu / total) * 100.0, 2) if total > 0 else None
    neg_pct = round((neg / total) * 100.0, 2) if total > 0 else None

    complaint_map: Dict[str, List[str]] = {}
    positive_map: Dict[str, List[str]] = {}
    product_complaints: List[Dict[str, Any]] = []
    delivery_complaints: List[Dict[str, Any]] = []
    service_complaints: List[Dict[str, Any]] = []

    for (_, r), sent, thms in zip(day_df.iterrows(), sentiments, themes_per_row):
        fid = str(r["feedback_id"])
        txt = str(r["feedback_text"])
        rating = float(r["customer_rating"])
        if sent == "Negative":
            for t in thms:
                complaint_map.setdefault(t, []).append(fid)
            rec = {
                "feedback_id": fid,
                "rating": rating,
                "product_id": str(r["product_id"]),
                "category": str(r["category"]),
                "channel": str(r["channel"]),
                "themes": thms,
                "feedback_text": txt,
            }
            if any(t in {"Product quality", "Product availability", "Pricing"} for t in thms):
                product_complaints.append(rec)
            if "Delivery delays" in thms:
                delivery_complaints.append(rec)
            if any(t in {"Staff behaviour", "Customer support"} for t in thms):
                service_complaints.append(rec)
        elif sent == "Positive":
            for t in thms:
                positive_map.setdefault(t, []).append(fid)

    common_complaints = [
        {"theme": t, "count": len(fids), "feedback_ids": fids}
        for t, fids in sorted(complaint_map.items(), key=lambda x: len(x[1]), reverse=True)
    ]
    common_positives = [
        {"theme": t, "count": len(fids), "feedback_ids": fids}
        for t, fids in sorted(positive_map.items(), key=lambda x: len(x[1]), reverse=True)
    ]

    method_label = (
        "Gemini AI Sentiment & Theme Classification (verified against raw records)"
        if used_ai
        else "Deterministic Rating & Keyword Baseline"
    )

    return FeedbackKPIs(
        available=True,
        reliable=meta.is_fully_reliable,
        total_feedback=total,
        average_rating=avg_rating,
        positive_count=pos,
        neutral_count=neu,
        negative_count=neg,
        positive_pct=pos_pct,
        neutral_pct=neu_pct,
        negative_pct=neg_pct,
        sentiment_method=method_label,
        common_complaint_themes=common_complaints,
        common_positive_themes=common_positives,
        product_complaints=product_complaints,
        delivery_complaints=delivery_complaints,
        service_complaints=service_complaints,
        data_notes=notes,
    )


def build_analytics_bundle(
    validations: Dict[str, ValidationResult],
    reporting_date: str,
    currency: str = "INR",
    period_start_date: Optional[str] = None,
    previous_snapshot: Optional[Dict[str, Any]] = None,
    expected_shift_minimums: Optional[Dict[str, int]] = None,
    ai_feedback_classifications: Optional[Dict[str, Dict[str, Any]]] = None,
) -> AnalyticsBundle:
    """Assemble full validated KPIs, comparisons, exceptions, and reliability score."""
    sales_val = validations["sales"]
    inv_val = validations["inventory"]
    staff_val = validations["staffing"]
    fb_val = validations["feedback"]

    sales_kpis = calculate_sales_kpis(sales_val, reporting_date, currency=currency, period_start_date=period_start_date)
    inv_kpis = calculate_inventory_kpis(
        inv_val,
        currency=currency,
        sales_df=sales_val.accepted_df if sales_val.metadata.is_usable_for_kpi else None,
    )
    wf_kpis = calculate_workforce_kpis(staff_val, reporting_date, expected_shift_minimums)
    fb_kpis = calculate_feedback_kpis(fb_val, reporting_date, ai_feedback_classifications)

    sources_meta: Dict[str, SourceMetadata] = {k: v.metadata for k, v in validations.items()}

    missing_feeds: List[str] = []
    warnings: List[str] = []
    degradation_reasons: List[str] = []
    corrective_actions: List[str] = []

    for k, meta in sources_meta.items():
        if meta.status in {SourceStatus.MISSING, SourceStatus.EMPTY, SourceStatus.INVALID, SourceStatus.PROCESSING_FAILED}:
            missing_feeds.append(f"{k} ({meta.status.value})")
            degradation_reasons.append(f"{k.title()} feed is {meta.status.value} (quality score 0%).")
        elif meta.status in {SourceStatus.INCOMPLETE, SourceStatus.STALE}:
            degradation_reasons.append(
                f"{k.title()} feed is {meta.status.value} ({meta.accepted_count}/{meta.record_count} accepted, completeness {meta.completeness_pct}%)."
            )
        for w in meta.warnings:
            warnings.append(f"[{k.upper()}] {w}")
        for e in meta.errors:
            warnings.append(f"[{k.upper()}] {e}")
        for act in meta.recommended_actions:
            if act not in corrective_actions:
                corrective_actions.append(act)

    comparison = compare_periods(
        reporting_date=reporting_date,
        sales_kpis=sales_kpis,
        workforce_kpis=wf_kpis,
        feedback_kpis=fb_kpis,
        sales_df=sales_val.accepted_df if sales_val.metadata.is_usable_for_kpi else None,
        staffing_df=staff_val.accepted_df if staff_val.metadata.is_usable_for_kpi else None,
        feedback_df=fb_val.accepted_df if fb_val.metadata.is_usable_for_kpi else None,
        previous_snapshot=previous_snapshot,
    )

    if comparison.comparable and sales_kpis.revenue_growth_pct is None and comparison.revenue_growth_pct is not None:
        sales_kpis.revenue_growth_pct = comparison.revenue_growth_pct

    # Operational exceptions
    exceptions: List[OperationalException] = []
    if missing_feeds:
        exceptions.append(
            OperationalException(
                domain="Data Quality",
                severity="CRITICAL",
                title="Incomplete Operational Feed Coverage",
                detail=f"Unavailable or invalid feeds: {', '.join(missing_feeds)}.",
            )
        )

    if sales_kpis.available and sales_kpis.revenue_growth_pct is not None and sales_kpis.revenue_growth_pct <= -10.0:
        exceptions.append(
            OperationalException(
                domain="Sales",
                severity="WARNING",
                title="Material Revenue Decline",
                detail=f"Net revenue changed by {sales_kpis.revenue_growth_pct:+.2f}% vs previous valid period.",
                metric_ref=f"{sales_kpis.revenue_growth_pct:+.2f}%",
            )
        )

    if inv_kpis.available and (inv_kpis.out_of_stock_count or 0) > 0:
        skus = ", ".join(p["product_name"] for p in inv_kpis.out_of_stock_products[:4])
        exceptions.append(
            OperationalException(
                domain="Inventory",
                severity="CRITICAL",
                title=f"{inv_kpis.out_of_stock_count} Out-of-Stock SKU(s)",
                detail=f"Zero available stock for: {skus}.",
                metric_ref=f"{inv_kpis.out_of_stock_count} OOS",
            )
        )

    if inv_kpis.available and (inv_kpis.low_stock_count or 0) > 0:
        skus = ", ".join(p["product_name"] for p in inv_kpis.low_stock_products[:4])
        exceptions.append(
            OperationalException(
                domain="Inventory",
                severity="WARNING",
                title=f"{inv_kpis.low_stock_count} Low-Stock SKU(s)",
                detail=f"At or below reorder threshold: {skus}.",
                metric_ref=f"{inv_kpis.low_stock_count} LOW",
            )
        )

    if inv_kpis.available and inv_kpis.excess_inventory_products:
        exceptions.append(
            OperationalException(
                domain="Inventory",
                severity="INFO",
                title=f"{len(inv_kpis.excess_inventory_products)} Excess Inventory SKU(s)",
                detail="Stock >= 90% of maximum capacity with low daily velocity.",
                metric_ref=f"{len(inv_kpis.excess_inventory_products)} EXCESS",
            )
        )

    if wf_kpis.available and (wf_kpis.absent_employees or 0) > 0:
        exceptions.append(
            OperationalException(
                domain="Workforce",
                severity="WARNING",
                title=f"{wf_kpis.absent_employees} Employee Absence(s) Recorded",
                detail=f"Attendance rate is {wf_kpis.attendance_percentage}% ({wf_kpis.present_employees}/{wf_kpis.scheduled_employees} present; {wf_kpis.unknown_status_employees} unknown).",
                metric_ref=f"{wf_kpis.attendance_percentage}%",
            )
        )

    if fb_kpis.available and (fb_kpis.negative_pct or 0) >= 25.0:
        top_theme = fb_kpis.common_complaint_themes[0]["theme"] if fb_kpis.common_complaint_themes else "General"
        exceptions.append(
            OperationalException(
                domain="Customer Feedback",
                severity="WARNING" if (fb_kpis.negative_pct or 0) < 40.0 else "CRITICAL",
                title="Elevated Negative Customer Sentiment",
                detail=f"{fb_kpis.negative_pct}% negative feedback (avg rating {fb_kpis.average_rating}/5). Leading complaint theme: {top_theme}.",
                metric_ref=f"{fb_kpis.average_rating}/5",
            )
        )

    # Deterministic overall data quality score (equal 25% weight across 4 sources)
    overall_dq_score = round(
        sum(m.data_quality_score for m in sources_meta.values()) / max(1, len(sources_meta)),
        2,
    )

    classifications = [m.reliability_classification for m in sources_meta.values()]
    usable_count = sum(1 for m in sources_meta.values() if m.is_usable_for_kpi)

    if all(c == ReliabilityClassification.COMPLETE for c in classifications) and overall_dq_score == 100.0:
        rel_status = "COMPLETE"
        can_conclude = True
    elif all(c == ReliabilityClassification.MISSING for c in classifications):
        rel_status = "MISSING"
        can_conclude = False
    elif all(c == ReliabilityClassification.INVALID for c in classifications):
        rel_status = "INVALID"
        can_conclude = False
    elif usable_count >= 2 and len(missing_feeds) == 0:
        rel_status = "PARTIAL"
        can_conclude = True
    elif usable_count >= 2:
        rel_status = "PARTIAL"
        can_conclude = False
    elif any(c == ReliabilityClassification.STALE for c in classifications) and usable_count == 1:
        rel_status = "STALE"
        can_conclude = False
    else:
        rel_status = "INSUFFICIENT"
        can_conclude = False

    is_demo = any(m.is_synthetic_demo for m in sources_meta.values())
    period_label = (
        f"{period_start_date} to {reporting_date}"
        if period_start_date and period_start_date != reporting_date
        else f"Daily Brief — {reporting_date}"
    )

    return AnalyticsBundle(
        reporting_date=reporting_date,
        reporting_period=period_label,
        currency=currency,
        generated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        is_synthetic_demo=is_demo,
        reliability_status=rel_status,
        data_quality_score=overall_dq_score,
        can_support_reliable_conclusion=can_conclude,
        degradation_reasons=degradation_reasons,
        recommended_corrective_actions=corrective_actions,
        sources=sources_meta,
        sales=sales_kpis,
        inventory=inv_kpis,
        workforce=wf_kpis,
        feedback=fb_kpis,
        comparison=comparison,
        exceptions=exceptions,
        data_quality_warnings=warnings,
        missing_feeds=missing_feeds,
    )
