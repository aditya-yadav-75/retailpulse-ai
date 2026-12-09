# RETAILPULSE AI
**Intelligence Behind Every Operation**  
Case Study 175 | AI and Prompt Engineering | ITM Skills University (B.Tech CSE, Semester II)

RETAILPULSE AI is a production-hardened retail operations intelligence platform built around a strict separation of responsibilities:

> **CODE CALCULATES. AI INTERPRETS. VALIDATION VERIFIES. HUMANS APPROVE.**

It consolidates four independent feeds (Sales, Inventory, Workforce, Customer Feedback), validates schemas and freshness without silently discarding invalid rows, computes financial KPIs with `Decimal` precision and Indian Rupee (`₹` / INR) default formatting, generates grounded daily management briefs via Google Gemini (`google-genai`) or an explicit Offline Demonstration Mode, enforces bcrypt + RBAC authentication (`Admin`, `Manager`, `Analyst`), persists snapshots and report artifacts to SQLite (local) or PostgreSQL (production), and guards SMTP email dispatch behind a strict `DRAFT → PENDING_APPROVAL → APPROVED → SENDING → DELIVERED` lifecycle.

---

## Features & Capabilities

- **Swiss Brutalism × Editorial Minimalism UI**: Dual-theme design system supporting **Light Mode** (`#F3F1EB`, `#EAE8E0`, `#111111`, `#B5121B`) and **Dark Mode** (`#101010`, `#181818`, `#222222`, `#F3F1EB`, `#D52A35`) across all 10 sections, charts, theme-reactive HTML tables, forms, expanders, and report previews.
- **Role-Based Access Control (RBAC)**: Bcrypt password hashing, session TTL expiration, initial Admin bootstrap from environment/secrets, self-service & admin password management, and server-side guards for `Admin`, `Manager`, and `Analyst`.
- **INR & Multi-Currency Consistency**: Indian numbering (`₹1,25,000.00`, `₹12,50,000.00`) by default, configurable to `INR`, `USD`, `EUR`, `GBP`, `AED`, or `SGD` without automatic FX conversion.
- **Data Quality & Reliability Engine**: Source-level completeness %, `0–100` Data Quality Score, reliability classifications (`COMPLETE`, `PARTIAL`, `STALE`, `INVALID`, `MISSING`, `PROCESSING FAILED`), quarantined record inspection, and corrective actions.
- **Grounded Gemini AI Integration**: Official `google-genai` SDK with timeouts, exponential backoff, rate-limit handling, connectivity test, Pydantic grounding checks, and untrusted-feedback prompt-injection isolation.
- **Exports & Durable Storage**: 4-page ReportLab PDF (Unicode `₹` + vector chart), 8-worksheet Excel with live formulas, responsive HTML, and CSV stored both locally (`reports/generated/`) and durably in the database (`report_artifacts`).
- **Validation Lab (`TC01–TC28`)**: Live executable suite verifying numerical accuracy, missing-data safety, currency formatting, velocity thresholds, approval lifecycle, duplicate delivery prevention, and audit persistence.

---

## Architecture & Technology Stack

- **Frontend**: Streamlit (`>=1.40.0`), Centralized CSS Variables (`modules/styles.py`), Plotly, Jinja2 HTML
- **Backend & Storage**: Python `3.11+` (`3.12.15`), Pandas, NumPy, Pydantic, `Decimal`, SQLite (local) / PostgreSQL via `psycopg` (production)
- **Security**: `bcrypt`, `core/security.py` HTML/XML escaping, upload validation, secret redaction
- **AI & Connectors**: `google-genai`, `gspread` + `google-auth`, `smtplib`
- **Automation & CI**: APScheduler (`core/scheduler.py`, `run_scheduler.py`), n8n workflow (`workflow/retailpulse_n8n_workflow.json`), GitHub Actions (`.github/workflows/ci.yml`), Pytest + Ruff

---

## Directory Structure

```text
retailpulse-ai/
├── .github/workflows/ci.yml            # CI pipeline (compile, ruff, pytest, secret scan)
├── .streamlit/
│   ├── config.toml                     # Native Streamlit base theme & sharp borders
│   └── secrets.toml.example            # Cloud secrets template (placeholders only)
├── app.py                              # RBAC-protected Streamlit entrypoint
├── run_scheduler.py                    # Standalone timezone-aware APScheduler worker
├── requirements.txt                    # Python dependencies
├── .env.example                        # Environment configuration template
├── .gitignore                          # Excludes secrets, venv, caches, local DBs
├── config/settings.py                  # Unified env + Streamlit Secrets configuration
├── core/
│   ├── analytics.py                    # Decimal-precision KPI, turnover & quality engine
│   ├── auth.py                         # Bcrypt authentication & Admin/Manager/Analyst RBAC
│   ├── audit.py                        # Audit trail logger
│   ├── comparison.py                   # Period-over-period comparison engine
│   ├── data_loader.py                  # Validated CSV/XLSX/XLS parser & INR demo generator
│   ├── database.py                     # Unified DB layer, migrations & approval lifecycle
│   ├── db_backend.py                   # SQLite + PostgreSQL connection abstraction
│   ├── emailer.py                      # Locked, approval-gated SMTP delivery
│   ├── formatting.py                   # INR Indian numbering & multi-currency formatter
│   ├── models.py                       # Pydantic domain & AI schemas
│   ├── scheduler.py                    # 15-step workflow orchestrator & overlap lock
│   ├── security.py                     # HTML/XML escaping, upload check & secret scrubbing
│   ├── sheets_connector.py             # Local JSON + cloud secret Google Sheets connector
│   ├── storage.py                      # Durable DB + local artifact storage
│   ├── validation_lab_runner.py        # CLI & UI executable TC01–TC28 suite
│   └── validator.py                    # Schema, freshness, duplicate & record validator
├── ai/                                 # Gemini client, prompt orchestrator & validator
├── prompts/                            # Grounded retail analyst system prompt
├── modules/                            # 10 Streamlit pages + centralized styles & state
├── reports/                            # PDF, HTML, 8-sheet Excel, CSV & curated samples/
├── workflow/                           # Complete 16-node n8n workflow JSON
├── docs/                               # Architecture, Workflow, Deployment, n8n & Case Study docs
└── tests/                              # Unit, security, database, integration & UI tests
```

---

## Local Installation & macOS Setup

Requires **Python 3.11 or 3.12+** (verified on Python `3.12.15`).

```bash
# 1. Clone repository
git clone https://github.com/aditya-yadav-75/retailpulse-ai.git
cd retailpulse-ai

# 2. Create and activate virtual environment
python3 -m venv .venv
source .venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Copy environment template
cp .env.example .env
```

---

## Environment Configuration & Integrations

1. **Authentication & User Roles**:
   - Roles: **Admin** (full access + user management + settings + automation), **Manager** (dashboards + analytics + report generation/approval/delivery), **Analyst** (read-only dashboards + analytics + historical reports + data quality).
   - Initial Admin Provisioning: Set `ADMIN_USERNAME` and `ADMIN_INITIAL_PASSWORD` (`>= 8` chars) in `.env` or Streamlit Secrets, or create the initial Admin via the local setup form on first launch. Never hardcode passwords.
   - Local Offline Demo Personas (`Demo Admin`, `Demo Manager`, `Demo Analyst`) are strictly limited to `APP_ENV=local` when `OFFLINE_DEMO_MODE=true`.
2. **Database Setup (Local SQLite & Production PostgreSQL)**:
   - Leave `DATABASE_URL` empty locally to use `database/retailpulse.db`.
   - For production, set `DATABASE_URL=postgresql://USER:PASSWORD@HOST:5432/retailpulse`. Schema tables, foreign keys, indexes, and `schema_migrations` apply automatically on startup.
3. **Gemini API Setup**:
   - Set `GEMINI_API_KEY` in `.env` or Streamlit Secrets (or session-only in `10 — Settings`), disable `Offline Demonstration Mode`, and click **TEST GEMINI API**.
4. **Google Sheets Configuration**:
   - Local: set `GOOGLE_SERVICE_ACCOUNT_JSON=/path/to/key.json`.
   - Cloud: set `[gcp_service_account]` in Streamlit Secrets or `GOOGLE_SERVICE_ACCOUNT_JSON_CONTENT`.
   - Share spreadsheets with the service account email and configure `GSHEET_*_URL` and `GSHEET_*_WORKSHEET`.
5. **SMTP / Gmail Configuration**:
   - Configure `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD` (App Password), `SMTP_SENDER_EMAIL`, and `DEFAULT_RECIPIENT_EMAIL`. Test via **TEST SMTP CONNECTION** in `10 — Settings`.

---

## Running Locally & Scheduler Setup

```bash
# Start Streamlit UI (http://localhost:8501)
source .venv/bin/activate
streamlit run app.py

# Run standalone timezone-aware scheduler worker (default 21:00 Asia/Kolkata)
python run_scheduler.py
```

- **n8n Integration**: Import [workflow/retailpulse_n8n_workflow.json](workflow/retailpulse_n8n_workflow.json) into n8n and configure environment variables and credentials per [docs/n8n_documentation.md](docs/n8n_documentation.md).

---

## Executing Tests & Generating Reports

```bash
source .venv/bin/activate
python -m compileall -q app.py run_scheduler.py ai config core modules reports tests
pytest -v
python core/validation_lab_runner.py
```

- **Curated Sample Deliverables**: Stored in `reports/samples/` (`sample_daily_brief.pdf`, `sample_daily_brief.xlsx`, `sample_daily_brief.html`, `sample_daily_brief_kpis.csv`, `retailpulse_validation_test_sheet.xlsx`).

---

## Cloud Deployment & Security Notes

- See [docs/deployment.md](docs/deployment.md) and [.streamlit/secrets.toml.example](.streamlit/secrets.toml.example) for Streamlit Community Cloud deployment steps.
- Production mode (`APP_ENV=production`) refuses to start without a PostgreSQL `DATABASE_URL` and `AUTH_REQUIRED=true`.
- Generated PDFs and HTML briefs are persisted in the `report_artifacts` database table so cloud restarts do not lose historical reports.

---

## Troubleshooting

- **`INVALID PRODUCTION CONFIGURATION` on startup**: Ensure `APP_ENV=production` is paired with a valid `postgresql://` `DATABASE_URL` and `AUTH_REQUIRED=true`.
- **Login screen shows no users**: Set `ADMIN_INITIAL_PASSWORD` (`>= 8` chars) in `.env` / Secrets, or create the initial Admin via the local setup form when `APP_ENV=local`.
- **Gemini / Sheets / SMTP show unconfigured**: Without external credentials, RETAILPULSE AI operates deterministically in Offline Demonstration Mode using local CSV/XLSX files.
