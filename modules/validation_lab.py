"""09 — Validation Lab page for RETAILPULSE AI."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from core.validation_lab_runner import run_all_validation_lab_tests
from modules.styles import (
    render_kpi_strip,
    render_masthead,
    render_section_header,
    render_table,
)
from reports.excel_generator import export_validation_lab_excel


def render_validation_lab() -> None:
    render_masthead(
        kicker="09 / NUMERICAL ACCURACY, MISSING-DATA & UPGRADE VERIFICATION",
        title="VALIDATION LAB",
        meta_items=[
            "SUITE: TC01–TC28 LIVE EXECUTABLE VERIFICATION",
            "ENGINE: PYTHON ANALYTICS + VALIDATOR + CURRENCY + APPROVAL + EXPORTS",
        ],
    )

    if "validation_lab_results" not in st.session_state:
        st.session_state["validation_lab_results"] = run_all_validation_lab_tests()

    c1, c2 = st.columns(2, vertical_alignment="bottom")
    with c1:
        if st.button("EXECUTE ALL 28 TEST CASES LIVE", type="primary", width="stretch", key="vl_run_all"):
            st.session_state["validation_lab_results"] = run_all_validation_lab_tests()
            st.rerun()

    results = st.session_state["validation_lab_results"]
    total = len(results)
    passed = sum(1 for r in results if r["Status"] == "PASS")
    failed = total - passed
    num_passed = sum(1 for r in results[:8] if r["Status"] == "PASS")
    miss_passed = sum(1 for r in results[8:20] if r["Status"] == "PASS")
    upg_passed = sum(1 for r in results[20:] if r["Status"] == "PASS")

    with c2:
        xlsx_bytes = export_validation_lab_excel(results)
        st.download_button(
            f"DOWNLOAD EXCEL TEST SHEET (TC01–TC{total})",
            data=xlsx_bytes,
            file_name="retailpulse_validation_test_sheet.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            width="stretch",
        )

    render_kpi_strip([
        ("TOTAL TEST CASES", str(total), f"Passed: {passed} | Failed: {failed}"),
        ("NUMERICAL (TC01–08)", f"{num_passed} / 8", "Core KPI formulas"),
        ("MISSING/EDGE (TC09–20)", f"{miss_passed} / 12", "Validation & AI fallback"),
        ("PLATFORM (TC21–28)", f"{upg_passed} / {max(0, total - 20)}", "INR, quality, velocity, lifecycle"),
    ])

    render_section_header("TC01–TC08 // NUMERICAL ACCURACY TESTS")
    render_table(pd.DataFrame(results[:8]))

    render_section_header("TC09–TC20 // MISSING-DATA, VALIDATION & AI FALLBACK TESTS")
    render_table(pd.DataFrame(results[8:20]))

    if len(results) > 20:
        render_section_header("TC21–TC28 // CURRENCY, QUALITY SCORE, VELOCITY & LIFECYCLE TESTS")
        render_table(pd.DataFrame(results[20:]))
