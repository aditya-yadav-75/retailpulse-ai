"""Period-over-Period Comparison Engine for RETAILPULSE AI.

Compares current reporting date KPIs against the previous valid reporting date
either from multi-day validated datasets or from historical SQLite snapshots.
Refuses comparison whenever previous-period data is missing or invalid.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, Optional

import pandas as pd

from core.models import FeedbackKPIs, PeriodComparison, SalesKPIs, WorkforceKPIs


def compare_periods(
    reporting_date: str,
    sales_kpis: SalesKPIs,
    workforce_kpis: WorkforceKPIs,
    feedback_kpis: FeedbackKPIs,
    sales_df: Optional[pd.DataFrame] = None,
    staffing_df: Optional[pd.DataFrame] = None,
    feedback_df: Optional[pd.DataFrame] = None,
    previous_snapshot: Optional[Dict[str, Any]] = None,
) -> PeriodComparison:
    """Compare current day metrics against previous valid day metrics."""
    try:
        prev_date_str = (
            datetime.strptime(reporting_date, "%Y-%m-%d").date() - timedelta(days=1)
        ).isoformat()
    except ValueError:
        return PeriodComparison(
            current_date=reporting_date,
            comparable=False,
            reason="Invalid reporting_date format for comparison.",
        )

    prev_rev: Optional[float] = None
    prev_tx: Optional[int] = None
    prev_units: Optional[int] = None
    prev_atv: Optional[float] = None
    prev_att: Optional[float] = None
    prev_rating: Optional[float] = None
    resolved_prev_date: Optional[str] = None

    # 1. Check in-file multi-day datasets first (exact previous calendar day)
    if sales_df is not None and not sales_df.empty and "transaction_date_parsed" in sales_df.columns:
        p_sales = sales_df[sales_df["transaction_date_parsed"] == prev_date_str]
        if not p_sales.empty:
            resolved_prev_date = prev_date_str
            prev_rev = round(float(p_sales["total_amount"].sum()), 2)
            prev_units = int(p_sales["quantity"].sum())
            prev_tx = int(p_sales["transaction_id"].nunique())
            if prev_tx > 0:
                prev_atv = round(prev_rev / prev_tx, 2)

    if staffing_df is not None and not staffing_df.empty and "scheduled_date_parsed" in staffing_df.columns:
        p_staff = staffing_df[staffing_df["scheduled_date_parsed"] == prev_date_str]
        if not p_staff.empty:
            sched = len(p_staff)
            pres = int(p_staff["attendance_status_norm"].isin({"Present", "Late", "Half-Day"}).sum())
            if sched > 0:
                prev_att = round((pres / sched) * 100.0, 2)
                resolved_prev_date = resolved_prev_date or prev_date_str

    if feedback_df is not None and not feedback_df.empty and "feedback_date_parsed" in feedback_df.columns:
        p_fb = feedback_df[feedback_df["feedback_date_parsed"] == prev_date_str]
        if not p_fb.empty:
            prev_rating = round(float(p_fb["customer_rating"].mean()), 2)
            resolved_prev_date = resolved_prev_date or prev_date_str

    # 2. Fall back to historical SQLite snapshot if in-file previous day wasn't present
    if resolved_prev_date is None and previous_snapshot is not None:
        if previous_snapshot.get("reliability_status") in {"COMPLETE", "RELIABLE", "PARTIAL"}:
            resolved_prev_date = previous_snapshot.get("reporting_date")
            prev_rev = previous_snapshot.get("total_revenue")
            prev_tx = previous_snapshot.get("total_transactions")
            prev_units = previous_snapshot.get("total_units_sold")
            prev_atv = previous_snapshot.get("average_transaction_value")
            prev_att = previous_snapshot.get("attendance_percentage")
            prev_rating = previous_snapshot.get("average_rating")

    if resolved_prev_date is None:
        return PeriodComparison(
            current_date=reporting_date,
            previous_date=None,
            comparable=False,
            reason="Previous-period validated data is unavailable; directional changes cannot be computed.",
        )

    rev_delta = None
    rev_growth = None
    if sales_kpis.available and sales_kpis.total_revenue is not None and prev_rev is not None:
        rev_delta = round(sales_kpis.total_revenue - prev_rev, 2)
        if prev_rev > 0:
            rev_growth = round((rev_delta / prev_rev) * 100.0, 2)

    tx_delta = (
        sales_kpis.total_transactions - prev_tx
        if sales_kpis.available and sales_kpis.total_transactions is not None and prev_tx is not None
        else None
    )
    units_delta = (
        sales_kpis.total_units_sold - prev_units
        if sales_kpis.available and sales_kpis.total_units_sold is not None and prev_units is not None
        else None
    )
    atv_delta = (
        round(sales_kpis.average_transaction_value - prev_atv, 2)
        if sales_kpis.available
        and sales_kpis.average_transaction_value is not None
        and prev_atv is not None
        else None
    )
    att_delta = (
        round(workforce_kpis.attendance_percentage - prev_att, 2)
        if workforce_kpis.available
        and workforce_kpis.attendance_percentage is not None
        and prev_att is not None
        else None
    )
    rating_delta = (
        round(feedback_kpis.average_rating - prev_rating, 2)
        if feedback_kpis.available
        and feedback_kpis.average_rating is not None
        and prev_rating is not None
        else None
    )

    return PeriodComparison(
        current_date=reporting_date,
        previous_date=resolved_prev_date,
        comparable=True,
        reason=f"Compared against validated period {resolved_prev_date}.",
        revenue_delta=rev_delta,
        revenue_growth_pct=rev_growth,
        transactions_delta=tx_delta,
        units_delta=units_delta,
        atv_delta=atv_delta,
        attendance_delta_pp=att_delta,
        rating_delta=rating_delta,
    )
