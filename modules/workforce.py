"""04 — Workforce Analytics page for RETAILPULSE AI."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core.models import AnalyticsBundle
from modules.state_helpers import get_active_theme, recompute_analytics_only
from modules.styles import (
    apply_brutalist_plotly_layout,
    get_palette,
    render_kpi_strip,
    render_masthead,
    render_section_header,
    render_table,
)


def render_workforce() -> None:
    theme = get_active_theme()
    p = get_palette(theme)
    bundle: AnalyticsBundle | None = st.session_state.get("analytics_bundle")
    vals = st.session_state.get("validations", {})

    render_masthead(
        kicker="04 / STAFFING & SHIFT COVERAGE",
        title="WORKFORCE ANALYTICS",
        meta_items=[
            f"REPORT DATE: {bundle.reporting_date if bundle else 'N/A'}",
            f"SOURCE STATUS: {bundle.sources['staffing'].reliability_classification.value if bundle else 'MISSING'}",
        ],
    )

    if not bundle or not bundle.workforce.available:
        st.error("Workforce analytics unavailable: Staffing feed is missing, empty, or invalid.")
        return

    wf = bundle.workforce
    render_kpi_strip([
        ("SCHEDULED", str(wf.scheduled_employees), "Current reporting date"),
        ("PRESENT", str(wf.present_employees), f"Hours worked: {wf.total_hours_worked}h"),
        ("ABSENT", str(wf.absent_employees), f"Unknown status: {wf.unknown_status_employees}"),
        ("ATTENDANCE RATE", f"{wf.attendance_percentage}%" if wf.attendance_percentage is not None else "N/A", "Present / Scheduled × 100"),
    ])

    with st.expander("CONFIGURE EXPECTED SHIFT HEADCOUNT REQUIREMENTS (OPTIONAL)"):
        cur_mins = st.session_state.get("expected_shift_minimums", {})
        c1, c2, c3, c4 = st.columns(4, vertical_alignment="bottom")
        m_min = c1.number_input("Morning Min", min_value=0, max_value=50, value=int(cur_mins.get("Morning", 0)))
        a_min = c2.number_input("Afternoon Min", min_value=0, max_value=50, value=int(cur_mins.get("Afternoon", 0)))
        e_min = c3.number_input("Evening Min", min_value=0, max_value=50, value=int(cur_mins.get("Evening", 0)))
        if c4.button("APPLY SHIFT MINIMUMS", width="stretch"):
            mins = {}
            if m_min > 0:
                mins["Morning"] = int(m_min)
            if a_min > 0:
                mins["Afternoon"] = int(a_min)
            if e_min > 0:
                mins["Evening"] = int(e_min)
            st.session_state["expected_shift_minimums"] = mins
            recompute_analytics_only()
            st.rerun()

    col_s, col_d = st.columns(2)
    with col_s:
        render_section_header("ATTENDANCE BY SHIFT")
        if wf.attendance_by_shift:
            sdf = pd.DataFrame(wf.attendance_by_shift)
            render_table(sdf)
            fig = go.Figure(go.Bar(x=sdf["shift"], y=sdf["present"], name="Present", marker_color=p["text"]))
            fig.add_trace(go.Bar(x=sdf["shift"], y=sdf["absent"], name="Absent", marker_color=p["accent"]))
            fig.update_layout(barmode="stack")
            apply_brutalist_plotly_layout(fig, theme=theme, height=260)
            st.plotly_chart(fig, width="stretch")

    with col_d:
        render_section_header("ATTENDANCE BY DEPARTMENT")
        if wf.attendance_by_department:
            render_table(pd.DataFrame(wf.attendance_by_department))

    if wf.shift_coverage_exceptions:
        render_section_header("SHIFT COVERAGE SHORTAGE EXCEPTIONS")
        st.error("Shift headcount fell below configured requirements:")
        render_table(pd.DataFrame(wf.shift_coverage_exceptions))

    if wf.missing_attendance_records:
        render_section_header("UNKNOWN / MISSING ATTENDANCE RECORDS (NEVER COUNTED AS ABSENT)")
        render_table(pd.DataFrame(wf.missing_attendance_records))

    staff_val = vals.get("staffing")
    if staff_val and not staff_val.rejected_df.empty:
        render_section_header("QUARANTINED / REJECTED STAFFING RECORDS")
        render_table(staff_val.rejected_df)
