# RETAILPULSE AI
**Intelligence Behind Every Operation**  
Case Study 175 | AI and Prompt Engineering | ITM Skills University (B.Tech Computer Science and Engineering, Semester II)

RETAILPULSE AI is a retail operations intelligence platform engineered around a strict separation of responsibilities:

> **CODE CALCULATES. AI INTERPRETS. VALIDATION VERIFIES. HUMANS APPROVE.**

It ingests four independent operational feeds (Sales, Inventory, Workforce, Customer Feedback), audits schemas and data freshness without silently discarding invalid rows, computes all KPIs programmatically in Python with Indian Rupee (`₹` / INR) default formatting, generates grounded daily management briefs using Google Gemini (`google-genai`) or an explicit Offline Demonstration Mode, exports print-ready 4-page PDFs / 8-worksheet Excel workbooks / HTML / CSV reports, and enforces a `DRAFT → PENDING_APPROVAL → APPROVED → DELIVERED` workflow before SMTP email dispatch.

---

## Key Features & Capabilities

- **Swiss Brutalism × Editorial Minimalism UI**: Dual-theme design system supporting **Light Mode** (`#F3F1EB` warm off-white, `#111111` typography, `#B5121B` accent) and **Dark Mode** (`#101010` background, `#181818` surface/tables, `#202020` inputs, `#F3F1EB` text, `#D52A35` accent), with responsive desktop, tablet, and mobile layouts.
- **INR & Multi-Currency Consistency**: Presentation-layer Indian numbering (`₹1,25,000.00`, `₹12,50,000.00`) by default, configurable to `INR`, `USD`, `EUR`, `GBP`, `AED`, or `SGD` in `10 — Settings` (without unconfigured FX conversion).
- **Data Quality & Reliability Engine**: Deterministic source-level completeness percentages, overall `0–100` Data Quality Score, reliability classifications (`COMPLETE`, `PARTIAL`, `STALE`, `INVALID`, `MISSING`, `PROCESSING FAILED`), quarantined record audit tables, and corrective recommendations.
- **Grounded Gemini AI Integration**: Uses the official `google-genai` SDK with configurable models, timeouts, exponential backoff, rate-limit handling, connectivity testing, structured JSON output validated by Pydantic, and untrusted-feedback prompt-injection isolation.
- **Offline Demonstration Mode**: Fully functional deterministic rule-based narrative generation with 7-day INR-denominated synthetic demo data (`data/demo/`), clearly labelled as synthetic demo output.
- **15-Step Workflow & Scheduling**: Manual execution and APScheduler (`21:00` daily default) with duplicate-run prevention, standalone daemon runner (`run_scheduler.py`), SQLite auditability, and exportable n8n workflow JSON.
- **Validation Lab (`TC01–TC28`)**: Live executable test suite proving numerical accuracy, missing-data safety, currency formatting, velocity thresholds, approval lifecycle, and 8-sheet Excel formulas.

---

## Architecture Overview

```
[Sales | Inventory | Workforce | Feedback] (CSV / XLSX / XLS / Google Sheets)
                    │
                    ▼
        Validation Engine (core/validator.py)
        ├── Accepted Records ──► Python Analytics & Comparison (core/analytics.py, core/comparison.py)
        └── Rejected Records ──► Quarantine Inspector & SQLite Audit (core/database.py)
                                        │
                                        ▼
                            Sanitized KPI JSON Payload
                                        │
                                        ▼
                Gemini AI (ai/gemini_client.py) OR Offline Demo Engine (ai/ai_analyzer.py)
                                        │
                                        ▼
                    Pydantic & Grounding Validator (ai/response_validator.py)
                                        │
                                        ▼
                    PDF / 8-Sheet Excel / HTML / CSV (reports/)
                                        │
                                        ▼
                    Manager Approval Gate ──► SMTP / Gmail Delivery (core/emailer.py)
```

---

## Technology Stack

- **Frontend**: Streamlit (`>=1.40.0`), Centralized CSS Variables (`modules/styles.py`), Plotly (`>=5.24.0`), Jinja2 HTML Templates
- **Backend & Analytics**: Python `3.11+` (tested on Python `3.12.15`), Pandas, NumPy, Pydantic, SQLite
- **AI Integration**: Official Google Gen AI SDK (`google-genai`)
- **Automation & Connectors**: APScheduler, `gspread` + `google-auth`, `smtplib`, n8n JSON workflow template
- **Reporting & Testing**: ReportLab (PDF), OpenPyXL & `xlrd` (Excel), Pytest

---

## Project Directory Structure

```text
retailpulse-ai/
├── app.py                              # Streamlit entrypoint & 10-page navigation
├── run_scheduler.py                    # Standalone APScheduler daemon process
├── requirements.txt                    # Python dependencies
├── .env.example                        # Environment configuration template (placeholders only)
├── .gitignore                          # Excludes secrets, venv, caches, SQLite DBs
├── .streamlit/config.toml              # Native Streamlit base theme & sharp borders
├── config/
│   └── settings.py                     # Typed settings & non-secret runtime persistence
├── core/
│   ├── analytics.py                    # Programmatic KPI, velocity, and quality score engine
│   ├── audit.py                        # Audit trail logger
│   ├── comparison.py                   # Period-over-period comparison engine
│   ├── data_loader.py                  # CSV/XLSX/XLS parser & INR 7-day synthetic generator
│   ├── database.py                     # SQLite persistence, migrations & indexes
│   ├── emailer.py                      # Approval-gated SMTP delivery & connection tester
│   ├── formatting.py                   # INR Indian numbering & multi-currency formatter
│   ├── models.py                       # Pydantic domain & AI data contracts
│   ├── scheduler.py                    # 15-step workflow orchestrator & APScheduler manager
│   ├── sheets_connector.py             # Optional Google Sheets connector
│   ├── validation_lab_runner.py        # Live executable TC01–TC28 suite
│   └── validator.py                    # Schema, freshness, duplicate & record validator
├── ai/
│   ├── ai_analyzer.py                  # Payload builder, Gemini caller & offline fallback
│   ├── gemini_client.py                # google-genai SDK wrapper with retries & timeout
│   └── response_validator.py           # Pydantic & grounding verification
├── prompts/
│   └── retail_analyst_system_prompt.txt
├── modules/                            # 10 Streamlit pages + centralized styles & state
│   ├── dashboard.py                    # 01 — Overview
│   ├── sales.py                        # 02 — Sales
│   ├── inventory.py                    # 03 — Inventory
│   ├── workforce.py                    # 04 — Workforce
│   ├── feedback.py                     # 05 — Customer Insights
│   ├── daily_brief.py                  # 06 — Daily Intelligence
│   ├── data_sources.py                 # 07 — Data Sources
│   ├── automation.py                   # 08 — Automation
│   ├── validation_lab.py               # 09 — Validation Lab
│   ├── settings.py                     # 10 — Settings
│   ├── state_helpers.py
│   └── styles.py
├── reports/
│   ├── excel_generator.py              # 8-worksheet Excel + CSV + Validation test sheet
│   ├── html_generator.py               # Responsive print-friendly HTML renderer
│   ├── pdf_generator.py                # 4-page ReportLab editorial PDF with vector chart
│   ├── templates/daily_brief.html
│   └── samples/                        # Case Study 175 sample outputs & test sheet
├── data/demo/                          # 7-day INR synthetic demonstration datasets
├── workflow/
│   └── retailpulse_n8n_workflow.json   # Exportable n8n workflow template
├── docs/                               # Complete Case Study 175 academic documentation
└── tests/                              # Automated Pytest suite
```

---

## Installation & Setup (macOS)

Requires **Python 3.11 or 3.12+** (verified on Python `3.12.15`).

```bash
# 1. Clone the repository and enter the project directory
git clone <your-github-repo-url>
cd retailpulse-ai

# 2. Create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Copy environment template (optional for Offline Demo Mode)
cp .env.example .env
```

---

## Environment & External Integration Configuration

### 1. Offline Demonstration Mode (Default)
By default (`OFFLINE_DEMO_MODE=true`), RETAILPULSE AI runs completely offline using deterministic rule-based summaries and the 7-day INR synthetic datasets in `data/demo/`. It never fakes live Gemini API calls.

### 2. Google Gemini API Setup
1. Obtain an API key from Google AI Studio.
2. Either set `GEMINI_API_KEY` in `.env` (never committed) or paste it into the session-only key field in `10 — Settings`.
3. Uncheck **Offline Demonstration Mode**, select a supported model (default `gemini-2.5-flash`), and click **TEST GEMINI API**.

### 3. Google Sheets Configuration (Optional)
1. Create a Google Cloud Service Account with Google Sheets API enabled and download its JSON key outside the repository (or keep it gitignored).
2. Share your target spreadsheets with the service account email.
3. Configure `GOOGLE_SERVICE_ACCOUNT_JSON`, spreadsheet URLs/IDs, and worksheet names in `.env` or `10 — Settings`, then click **TEST GOOGLE SHEETS CONNECTION**.
4. Local CSV/XLSX/XLS uploads in `07 — Data Sources` remain fully independent.

### 4. SMTP / Gmail Delivery Configuration (Optional)
1. Configure `SMTP_HOST`, `SMTP_PORT` (`587`), `SMTP_USERNAME`, `SMTP_PASSWORD` (e.g., a Gmail App Password), and `DEFAULT_RECIPIENT_EMAIL` in `.env` or `10 — Settings`.
2. Verify via **TEST SMTP CONNECTION**.
3. Reports can only be emailed after reaching `APPROVED` status in `06 — Daily Intelligence`.

---

## Running Locally

```bash
# Launch the Streamlit application (http://localhost:8501)
source .venv/bin/activate
streamlit run app.py

# Optional: Run standalone 9:00 PM APScheduler background daemon
python run_scheduler.py
```

---

## Executing Tests & Generating Reports

```bash
# Run the complete automated Pytest suite (19 test cases including TC01–TC28)
source .venv/bin/activate
pytest -v

# Syntax & import verification
python -m compileall app.py run_scheduler.py ai config core modules reports tests
```

- **Interactive Reports**: Click **EXECUTE DAILY WORKFLOW** on `01 — Overview` or **GENERATE & SAVE BRIEF** on `06 — Daily Intelligence` to generate and download the 4-page PDF, 8-worksheet Excel workbook, CSV KPIs, and HTML brief.
- **Academic Sample Deliverables**: Pre-generated sample artifacts are stored in `reports/samples/` (`sample_daily_brief.pdf`, `sample_daily_brief.xlsx`, `sample_daily_brief.html`, `sample_daily_brief_kpis.csv`, `retailpulse_validation_test_sheet.xlsx`).

---

## Known External Integration Requirements
- Live AI briefs require a valid `GEMINI_API_KEY` and network access.
- Live spreadsheet ingestion requires a Google Service Account JSON key and shared spreadsheet access.
- Live email dispatch requires valid SMTP/Gmail credentials and explicit manager approval.
- External n8n execution requires importing `workflow/retailpulse_n8n_workflow.json` into a hosted or local n8n instance.
