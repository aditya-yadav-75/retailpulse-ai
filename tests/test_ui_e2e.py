"""End-to-end UI tests via Streamlit AppTest covering auth, RBAC, Light/Dark modes, and all 10 pages."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


def test_unauthenticated_gate_and_demo_roles():
    at = AppTest.from_file(APP_PATH, default_timeout=25)
    at.run()
    assert not at.exception
    # Unauthenticated: sidebar navigation should not be rendered yet
    assert len(at.sidebar.radio) == 0

    # Sign in as Demo Analyst -> read-only subset (no Automation, no Settings)
    anl_btn = [b for b in at.button if "DEMO ANALYST" in b.label][0]
    anl_btn.click().run()
    assert not at.exception
    nav_opts = at.sidebar.radio[0].options
    assert "01 — Overview" in nav_opts
    assert "08 — Automation" not in nav_opts
    assert "10 — Settings" not in nav_opts

    # Sign out
    signout_btn = [b for b in at.sidebar.button if "SIGN OUT" in b.label][0]
    signout_btn.click().run()
    assert st_unauth(at)


def st_unauth(at: AppTest) -> bool:
    return at.session_state["auth_user"] is None


def test_admin_all_10_pages_light_and_dark_mode():
    at = AppTest.from_file(APP_PATH, default_timeout=25)
    at.run()
    adm_btn = [b for b in at.button if "DEMO ADMIN" in b.label][0]
    adm_btn.click().run()
    assert not at.exception

    pages = [
        "01 — Overview",
        "02 — Sales",
        "03 — Inventory",
        "04 — Workforce",
        "05 — Customer Insights",
        "06 — Daily Intelligence",
        "07 — Data Sources",
        "08 — Automation",
        "09 — Validation Lab",
        "10 — Settings",
    ]
    assert at.sidebar.radio[0].options == pages

    for page in pages:
        at.sidebar.radio[0].set_value(page).run()
        assert not at.exception, f"Light mode exception on {page}: {at.exception}"

    # Switch to Dark Mode immediately in Settings
    dark_radio = [r for r in at.radio if r.options == ["light", "dark"]][0]
    dark_radio.set_value("dark").run()
    assert at.session_state["theme"] == "dark"

    for page in pages:
        at.sidebar.radio[0].set_value(page).run()
        assert not at.exception, f"Dark mode exception on {page}: {at.exception}"
        assert at.session_state["theme"] == "dark"

    # Restore Light mode cleanly
    at.sidebar.radio[0].set_value("10 — Settings").run()
    light_radio = [r for r in at.radio if r.options == ["light", "dark"]][0]
    light_radio.set_value("light").run()
    assert at.session_state["theme"] == "light"


def test_manager_generate_and_approve_brief_in_ui():
    at = AppTest.from_file(APP_PATH, default_timeout=25)
    at.run()
    mgr_btn = [b for b in at.button if "DEMO MANAGER" in b.label][0]
    mgr_btn.click().run()
    assert not at.exception

    at.sidebar.radio[0].set_value("06 — Daily Intelligence").run()
    gen_btn = [b for b in at.button if "GENERATE" in b.label][0]
    gen_btn.click().run()
    assert not at.exception

    approve_btn = [b for b in at.button if "APPROVE REPORT" in b.label][0]
    approve_btn.click().run()
    assert not at.exception
