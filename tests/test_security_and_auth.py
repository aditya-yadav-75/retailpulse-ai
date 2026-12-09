"""Security, Authentication, RBAC, XSS/HTML Injection, and Upload Validation tests."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from core.auth import (
    authenticate_demo_persona,
    authenticate_user,
    change_password,
    create_user,
    hash_password,
    has_permission,
    is_session_expired,
    require_permission,
    verify_password,
)
from core.models import AnalyticsBundle, StructuredAIBrief
from core.security import (
    escape_html,
    escape_xml_for_pdf,
    redact_secrets,
    validate_upload_file,
)
from reports.html_generator import render_daily_brief_html
from reports.pdf_generator import generate_daily_brief_pdf


def test_bcrypt_hashing_and_authentication(tmp_path: Path):
    db_file = tmp_path / "auth_test.db"
    hashed = hash_password("StrongPass!123")
    assert hashed != "StrongPass!123"
    assert hashed.startswith("$2")
    assert verify_password("StrongPass!123", hashed)
    assert not verify_password("WrongPass", hashed)

    user = create_user("mgr_one", "Store Manager", "Manager", "ManagerPass!123", db_path=db_file)
    assert user["role"] == "Manager"

    ok_session = authenticate_user("mgr_one", "ManagerPass!123", db_path=db_file)
    assert ok_session is not None
    assert ok_session["role"] == "Manager"
    assert "password_hash" not in ok_session

    bad_session = authenticate_user("mgr_one", "WrongPassword", db_path=db_file)
    assert bad_session is None


def test_rbac_permissions_for_admin_manager_analyst(tmp_path: Path):
    db_file = tmp_path / "rbac.db"
    admin = create_user("adm1", "Admin", "Admin", "AdminPass!123", db_path=db_file)
    mgr = create_user("mgr1", "Manager", "Manager", "MgrPass!1234", db_path=db_file)
    analyst = create_user("anl1", "Analyst", "Analyst", "AnlPass!1234", db_path=db_file)

    assert has_permission(admin, "manage_users")
    assert has_permission(admin, "manage_settings")
    assert has_permission(mgr, "approve_reports")
    assert has_permission(mgr, "deliver_reports")
    assert not has_permission(mgr, "manage_users")
    assert not has_permission(mgr, "manage_settings")

    assert has_permission(analyst, "view_dashboards")
    assert has_permission(analyst, "view_reports")
    assert not has_permission(analyst, "approve_reports")
    assert not has_permission(analyst, "deliver_reports")
    assert not has_permission(analyst, "generate_reports")

    with pytest.raises(PermissionError):
        require_permission(analyst, "approve_reports")
    with pytest.raises(PermissionError):
        create_user("evil", "Evil", "Admin", "EvilPass!123", actor_user=analyst, db_path=db_file)


def test_demo_login_blocked_in_production_and_session_expiry(tmp_path: Path):
    with pytest.raises(PermissionError):
        authenticate_demo_persona("Admin", is_production=True, offline_demo_mode=True)
    with pytest.raises(PermissionError):
        authenticate_demo_persona("Admin", is_production=False, offline_demo_mode=False)

    demo = authenticate_demo_persona("Analyst", is_production=False, offline_demo_mode=True)
    assert demo["is_demo_session"] is True
    assert not is_session_expired(demo, ttl_minutes=60)

    expired = dict(demo)
    expired["authenticated_at"] = (datetime.now() - timedelta(hours=10)).isoformat()
    assert is_session_expired(expired, ttl_minutes=60)


def test_password_change_requires_current_password(tmp_path: Path):
    db_file = tmp_path / "pw.db"
    create_user("user1", "User One", "Analyst", "InitialPass!123", db_path=db_file)
    with pytest.raises(PermissionError):
        change_password("user1", "NewPass!1234", current_password="wrong", db_path=db_file)
    change_password("user1", "NewPass!1234", current_password="InitialPass!123", db_path=db_file)
    assert authenticate_user("user1", "NewPass!1234", db_path=db_file) is not None


def test_html_xss_and_pdf_xml_injection_prevention(tmp_path: Path):
    xss_payload = '<script>alert("xss")</script><img src=x onerror="evil()"> & "attrs"'
    escaped = escape_html(xss_payload)
    assert "<script>" not in escaped
    assert "&lt;script&gt;" in escaped
    assert "&quot;" in escaped

    xml_safe = escape_xml_for_pdf(xss_payload)
    assert "<script>" not in xml_safe
    assert "&lt;script&gt;" in xml_safe

    bundle = AnalyticsBundle(
        reporting_date="2026-12-09",
        reporting_period="Daily Brief — 2026-12-09",
        generated_at="2026-12-09 12:00:00",
    )
    brief = StructuredAIBrief(
        mode="offline_demo",
        model_used="offline-deterministic-rule-engine",
        generated_at="2026-12-09 12:00:00",
        is_synthetic_demo=True,
        executive_summary=f"Summary with untrusted text: {xss_payload}",
        sales_performance=f"Sales text {xss_payload}",
        inventory_alerts="Inventory ok",
        workforce_overview="Workforce ok",
        customer_feedback=f"Customer said: {xss_payload}",
        data_quality=f"Quality note {xss_payload}",
    )
    html_out = render_daily_brief_html(bundle, brief, report_id="RPT-XSS")
    assert "<script>alert" not in html_out
    assert "&lt;script&gt;alert" in html_out

    pdf_path = generate_daily_brief_pdf(bundle, brief, output_path=tmp_path / "xss.pdf", report_id="RPT-XSS")
    assert pdf_path.exists()


def test_upload_validation_and_secret_redaction():
    ok_ext, err_ext = validate_upload_file(b"a,b\n1,2", "malware.exe")
    assert not ok_ext and "Unsupported" in (err_ext or "")

    ok_trav, err_trav = validate_upload_file(b"a,b\n1,2", "../../etc/passwd.csv")
    assert not ok_trav and "Invalid" in (err_trav or "")

    ok_size, err_size = validate_upload_file(b"x" * (2 * 1024 * 1024), "big.csv", max_mb=1)
    assert not ok_size and "exceeds" in (err_size or "")

    ok_valid, err_valid = validate_upload_file(b"a,b\n1,2", "sales.csv", max_mb=25)
    assert ok_valid and err_valid is None

    fake_token = "AIza" + "SyD1234567890ABCDEFGHIJKLMNOP"
    scrubbed = redact_secrets(f"Error calling Google API with key {fake_token}")
    assert "AIzaSy" not in scrubbed
    assert "[REDACTED]" in scrubbed
