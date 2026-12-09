"""Tests for Final Remediation Patch: Production Startup Fail-Closed, Feedback RBAC, and n8n Merge."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from ai.ai_analyzer import classify_feedback_with_gemini
from config.settings import AppSettings, validate_production_startup
from core.auth import bootstrap_initial_admin, create_user
from core.db_backend import get_db_session
from core.models import AnalyticsBundle
from core.validator import (
    validate_feedback,
    validate_inventory,
    validate_sales,
    validate_staffing,
)
from modules.feedback import execute_ai_feedback_classification
from run_scheduler import validate_worker_startup

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")
N8N_PATH = Path(__file__).resolve().parent.parent / "workflow" / "retailpulse_n8n_workflow.json"


# ---------------------------------------------------------------------------
# FIX 1: Production Fail-Closed Startup & PostgreSQL / Admin Safeguards
# ---------------------------------------------------------------------------


def test_production_startup_blocks_missing_and_invalid_database_url(monkeypatch):
    cfg = AppSettings(app_env="production", auth_required=True, offline_demo_mode=False)

    # Missing DATABASE_URL
    monkeypatch.delenv("DATABASE_URL", raising=False)
    ok_miss, issues_miss = validate_production_startup(cfg)
    assert not ok_miss
    assert any("DATABASE_URL" in msg for msg in issues_miss)

    # Invalid DATABASE_URL (sqlite URI & missing hostname, contains secret token)
    monkeypatch.setenv("DATABASE_URL", "sqlite:///local.db")
    ok_sql, issues_sql = validate_production_startup(cfg)
    assert not ok_sql
    assert any("PostgreSQL" in msg for msg in issues_sql)

    monkeypatch.setenv("DATABASE_URL", "postgresql://secretuser:SuperSecretPass!@/missinghost")
    ok_host, issues_host = validate_production_startup(cfg)
    assert not ok_host
    assert all("SuperSecretPass!" not in msg for msg in issues_host)


def test_production_startup_unreachable_postgres_fails_closed_without_traceback(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("OFFLINE_DEMO_MODE", "false")
    monkeypatch.setenv("DATABASE_URL", "postgresql://audituser:TopSecretPass!@127.0.0.1:59999/nodb")

    # Direct startup check catches operational error & scrubs password
    cfg = AppSettings(app_env="production", auth_required=True, offline_demo_mode=False)
    ok, issues = validate_production_startup(cfg)
    assert not ok
    assert any("connection" in msg.lower() for msg in issues)
    assert all("TopSecretPass!" not in msg for msg in issues)

    # Streamlit AppTest must render STARTUP BLOCKED cleanly (ZERO uncaught exceptions)
    at = AppTest.from_file(APP_PATH, default_timeout=20)
    at.run()
    assert not at.exception
    assert len(at.error) >= 1
    assert all("TopSecretPass!" not in e.value for e in at.error)
    assert len(at.sidebar.radio) == 0


def test_production_startup_postgres_success_and_admin_bootstrap_rules(monkeypatch):
    cfg = AppSettings(app_env="production", auth_required=True, offline_demo_mode=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql://postgres:pw@localhost:5432/retailpulse")

    def _mock_connect(table_exists: bool, active_admins: int):
        mock_conn = MagicMock()
        mock_conn.__enter__.return_value = mock_conn
        mock_conn.__exit__.return_value = False

        def _exec(sql, params=None):
            res = MagicMock()
            if "to_regclass" in sql:
                res.fetchone.return_value = ("users",) if table_exists else (None,)
            elif "COUNT(*)" in sql:
                res.fetchone.return_value = (active_admins,)
            else:
                res.fetchone.return_value = (1,)
            return res

        mock_conn.execute.side_effect = _exec
        return mock_conn

    # Connected Postgres with 0 admins & missing ADMIN_INITIAL_PASSWORD -> blocked
    monkeypatch.delenv("ADMIN_INITIAL_PASSWORD", raising=False)
    with patch("psycopg.connect", return_value=_mock_connect(table_exists=True, active_admins=0)):
        ok_no_adm, issues_no_adm = validate_production_startup(cfg)
    assert not ok_no_adm
    assert any("ADMIN_INITIAL_PASSWORD" in i for i in issues_no_adm)

    # Connected Postgres with existing active Admin & no ADMIN_INITIAL_PASSWORD -> passes
    with patch("psycopg.connect", return_value=_mock_connect(table_exists=True, active_admins=1)):
        ok_existing, issues_existing = validate_production_startup(cfg)
    assert ok_existing and not issues_existing

    # Connected Postgres with fresh empty schema & valid ADMIN_INITIAL_PASSWORD -> passes
    monkeypatch.setenv("ADMIN_INITIAL_PASSWORD", "StrongProdAdmin!9")
    with patch("psycopg.connect", return_value=_mock_connect(table_exists=False, active_admins=0)):
        ok_boot, issues_boot = validate_production_startup(cfg)
    assert ok_boot and not issues_boot


def test_initial_admin_bootstrap_never_overwrites_existing_account(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "no_overwrite.db"
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("ADMIN_USERNAME", "admin")
    monkeypatch.setenv("ADMIN_INITIAL_PASSWORD", "FirstAdminPass!1")
    ok1, _ = bootstrap_initial_admin(db_path=db_file)
    assert ok1

    # Attempt re-bootstrap with a different password must NOT overwrite existing Admin
    monkeypatch.setenv("ADMIN_INITIAL_PASSWORD", "DifferentPass!999")
    ok2, msg2 = bootstrap_initial_admin(db_path=db_file)
    assert ok2 and "initialized" in msg2.lower()

    from core.auth import authenticate_user

    assert authenticate_user("admin", "FirstAdminPass!1", db_path=db_file) is not None
    assert authenticate_user("admin", "DifferentPass!999", db_path=db_file) is None


def test_no_sqlite_fallback_in_production(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="SQLite fallback is strictly forbidden"):
        with get_db_session(db_path=tmp_path / "should_never_exist.db") as _db:
            pass
    assert not (tmp_path / "should_never_exist.db").exists()


def test_scheduler_refuses_invalid_production_configuration(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    ok, _cfg, issues = validate_worker_startup(AppSettings(app_env="production", auth_required=True))
    assert not ok and issues

    env = os.environ.copy()
    env["APP_ENV"] = "production"
    env.pop("DATABASE_URL", None)
    proc = subprocess.run(
        [sys.executable, "run_scheduler.py"],
        capture_output=True,
        text=True,
        env=env,
        timeout=10,
    )
    assert proc.returncode != 0
    assert "STARTUP BLOCKED" in proc.stderr


# ---------------------------------------------------------------------------
# FIX 2: Feedback Module RBAC (Admin / Manager / Analyst)
# ---------------------------------------------------------------------------


def test_feedback_gemini_classification_rbac_admin_manager_analyst(tmp_path: Path):
    db_file = tmp_path / "fb_rbac.db"
    admin = create_user("fb_adm", "Admin User", "Admin", "AdminPass!123", db_path=db_file)
    mgr = create_user("fb_mgr", "Mgr User", "Manager", "ManagerPass!123", db_path=db_file)
    analyst = create_user("fb_anl", "Analyst User", "Analyst", "AnalystPass!123", db_path=db_file)

    fb_df = pd.DataFrame([
        {
            "feedback_id": "FB-100",
            "feedback_date": "2026-12-09",
            "customer_rating": 2.0,
            "feedback_text": "Delivery took too long",
            "product_id": "P-1",
            "category": "Electronics",
            "channel": "Online",
        }
    ])
    val_res = validate_feedback(fb_df, "fb.csv", "2026-12-09 12:00:00", "2026-12-09")
    full_vals = {
        "sales": validate_sales(None, reporting_date="2026-12-09"),
        "inventory": validate_inventory(None, reporting_date="2026-12-09"),
        "staffing": validate_staffing(None, reporting_date="2026-12-09"),
        "feedback": val_res,
    }
    bundle = AnalyticsBundle(
        reporting_date="2026-12-09",
        reporting_period="Daily Brief — 2026-12-09",
        generated_at="2026-12-09 12:00:00",
    )
    cfg = AppSettings(offline_demo_mode=False, gemini_model="gemini-2.5-flash")

    # Direct execution & helper path must refuse Analyst BEFORE hitting GeminiClient
    with patch("ai.ai_analyzer.GeminiClient") as mock_cls:
        with pytest.raises(PermissionError):
            execute_ai_feedback_classification(
                actor_user=analyst,
                bundle=bundle,
                vals=full_vals,
                cfg=cfg,
                api_key="dummy-key",
            )
        with pytest.raises(PermissionError):
            classify_feedback_with_gemini(
                val_res.accepted_df,
                api_key="dummy-key",
                offline_demo_mode=False,
                actor_user=analyst,
            )
        with pytest.raises(PermissionError):
            execute_ai_feedback_classification(
                actor_user=None,
                bundle=bundle,
                vals=full_vals,
                cfg=cfg,
                api_key="dummy-key",
            )
        mock_cls.assert_not_called()

    # Manager and Admin ARE authorized to execute live Gemini classification
    payload_json = json.dumps({"items": [{"feedback_id": "FB-100", "sentiment": "Negative", "themes": ["Delivery delays"]}]})
    with patch("ai.ai_analyzer.GeminiClient") as mock_cls:
        mock_cls.return_value.generate_structured_json.return_value = payload_json
        out_mgr = execute_ai_feedback_classification(
            actor_user=mgr,
            bundle=bundle,
            vals=full_vals,
            cfg=cfg,
            api_key="dummy-key",
        )
        out_adm = execute_ai_feedback_classification(
            actor_user=admin,
            bundle=bundle,
            vals=full_vals,
            cfg=cfg,
            api_key="dummy-key",
        )
    assert out_mgr is not None and out_mgr.feedback.available
    assert out_adm is not None and out_adm.feedback.available


def test_feedback_ui_analyst_preserves_analytics_and_hides_gemini_trigger(monkeypatch):
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("OFFLINE_DEMO_MODE", "true")
    at = AppTest.from_file(APP_PATH, default_timeout=25)
    at.run()

    anl_btn = [b for b in at.button if "DEMO ANALYST" in b.label][0]
    anl_btn.click().run()

    # Even if live key & non-offline setting exist in session, Analyst cannot see trigger button
    at.session_state["api_key_override"] = "dummy-live-key"
    at.session_state["app_settings"].offline_demo_mode = False
    at.sidebar.radio[0].set_value("05 — Customer Insights").run()

    assert not at.exception
    assert not any("RUN GEMINI SENTIMENT" in b.label for b in at.button)
    assert any("Manager or Admin role is required" in m.value for m in at.info)


# ---------------------------------------------------------------------------
# FIX 3: n8n Workflow Merge Node & Connection Graph Validation
# ---------------------------------------------------------------------------


def test_n8n_workflow_merge_node_and_graph_integrity():
    wf = json.loads(N8N_PATH.read_text(encoding="utf-8"))
    nodes = wf.get("nodes", [])
    conns = wf.get("connections", {})

    assert len(nodes) == 16
    node_ids = [n["id"] for n in nodes]
    node_names = [n["name"] for n in nodes]
    assert len(node_ids) == len(set(node_ids))
    assert len(node_names) == len(set(node_names))
    name_set = set(node_names)

    merge_node = next(n for n in nodes if n["name"] == "06. Aggregate 4 Feeds")
    assert merge_node["type"] == "n8n-nodes-base.merge"
    assert merge_node["parameters"]["mode"] == "append"
    assert merge_node["parameters"]["numberInputs"] == 4

    expected_feed_indices = {
        "02. Retrieve Sales Feed": 0,
        "03. Retrieve Inventory Feed": 1,
        "04. Retrieve Staffing Feed": 2,
        "05. Retrieve Feedback Feed": 3,
    }
    observed_indices = {}
    for src_name, expected_idx in expected_feed_indices.items():
        targets = conns[src_name]["main"][0]
        assert len(targets) == 1
        assert targets[0]["node"] == "06. Aggregate 4 Feeds"
        observed_indices[src_name] = targets[0]["index"]
        assert targets[0]["index"] == expected_idx

    assert sorted(observed_indices.values()) == [0, 1, 2, 3]

    # Verify all downstream connections target existing nodes and no placeholders remain
    for src_name, branches in conns.items():
        assert src_name in name_set
        for branch_list in branches.get("main", []):
            for edge in branch_list:
                assert edge["node"] in name_set

    raw_text = N8N_PATH.read_text(encoding="utf-8").lower()
    assert "placeholder" not in raw_text
    assert "todo" not in raw_text
