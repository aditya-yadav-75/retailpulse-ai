# RETAILPULSE AI — Cloud & Production Deployment Guide

## 1. Ephemeral Filesystem Warning
Platforms such as **Streamlit Community Cloud**, Render, or container services use **ephemeral filesystems**. Do **not** rely on local SQLite (`database/retailpulse.db`) or `reports/generated/` files for production persistence across restarts.

Instead, RETAILPULSE AI provides:
- **PostgreSQL Backend (`DATABASE_URL`)** via `core/db_backend.py` (`psycopg` v3).
- **Persistent Report Artifact Storage (`report_artifacts` table)** via `core/storage.py` so generated PDFs and HTML briefs are stored in PostgreSQL alongside report metadata.

---

## 2. Streamlit Community Cloud Setup
1. **Repository & Entrypoint**:
   - Repository: `https://github.com/aditya-yadav-75/retailpulse-ai`
   - Branch: `main`
   - Main file path: `app.py`
   - Python version: `3.12`
2. **Required Secrets** (paste into **App Settings → Secrets**, referencing `.streamlit/secrets.toml.example`):
   ```toml
   APP_ENV = "production"
   AUTH_REQUIRED = "true"
   REPORTING_CURRENCY = "INR"
   OFFLINE_DEMO_MODE = "false"

   ADMIN_USERNAME = "admin"
   ADMIN_INITIAL_PASSWORD = "REPLACE_WITH_STRONG_PASSWORD"

   DATABASE_URL = "postgresql://USER:PASSWORD@HOST:5432/retailpulse"
   GEMINI_API_KEY = "REPLACE_WITH_GEMINI_API_KEY"
   ```
3. **Production Fail-Closed Validation**:
   - At startup, `validate_production_startup()` verifies `DATABASE_URL` uses `postgresql://` and `AUTH_REQUIRED=true`. If missing, the application blocks startup with an explicit configuration checklist instead of falling back to insecure defaults.

---

## 3. Standalone Worker / External Scheduler
Streamlit Community Cloud only runs while user sessions are active. For reliable 21:00 daily execution in production, choose one of:
1. **Dedicated Worker Process** (Railway / Fly.io / VM / systemd):
   ```bash
   python run_scheduler.py
   ```
   Uses `SCHEDULER_TIMEZONE` (default `Asia/Kolkata`) with idempotent daily run locking.
2. **External n8n Workflow**:
   Import `workflow/retailpulse_n8n_workflow.json` into your n8n server and configure Google Sheets, Gemini, and SMTP credentials.

---

## 4. Production Security Checklist
- [ ] `APP_ENV = "production"` and `AUTH_REQUIRED = "true"`
- [ ] `ADMIN_INITIAL_PASSWORD` rotated after first login (or created via Admin panel)
- [ ] `DATABASE_URL` points to managed PostgreSQL with TLS
- [ ] `GEMINI_API_KEY` and `SMTP_PASSWORD` set only in Secrets / environment variables
- [ ] `.streamlit/secrets.toml` and `.env` are **never** committed to Git
