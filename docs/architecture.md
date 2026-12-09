# RETAILPULSE AI — System Architecture (Case Study 175)

## 1. Architectural Principle

**CODE CALCULATES. AI INTERPRETS. VALIDATION VERIFIES. HUMANS APPROVE.**

RETAILPULSE AI enforces a strict boundary between deterministic data engineering and generative AI interpretation:

1. **Ingestion (`core/data_loader.py`, `core/sheets_connector.py`)**: Reads CSV, XLSX, XLS, or configured Google Sheets independently across four operational domains (Sales, Inventory, Workforce, Customer Feedback).
2. **Validation (`core/validator.py`)**: Audits schemas, types, dates, duplicates, negative values, inconsistent line-item totals, and source staleness. Rejected rows are quarantined in `rejected_df` with explicit reasons—never silently deleted.
3. **Analytics & Comparison (`core/analytics.py`, `core/comparison.py`)**: Computes every numerical KPI, delta, growth percentage, and exception in pure Python/Pandas/NumPy with zero-denominator protection.
4. **AI Interpretation (`ai/gemini_client.py`, `ai/ai_analyzer.py`, `ai/response_validator.py`)**: Sends sanitized, validated JSON to the official `google-genai` SDK (or runs deterministic Offline Demonstration Mode) and validates the structured JSON output with Pydantic before display.
5. **Reporting & Persistence (`reports/`, `core/database.py`)**: Renders editorial 4-page PDFs (ReportLab), HTML briefs (Jinja2), and multi-sheet Excel workbooks, persisting immutable snapshots and audit logs in SQLite.
6. **Automation & Approval (`core/scheduler.py`, `run_scheduler.py`, `core/emailer.py`)**: Orchestrates the 15-step workflow on schedule (APScheduler, default 21:00 daily) or manually, requiring explicit manager approval before SMTP email delivery.

## 2. System Architecture Diagram

```mermaid
flowchart TD
    S1["Sales Feed (CSV/XLSX/GSheet)"] --> VAL["Validation Engine (core/validator.py)"]
    S2["Inventory Feed (CSV/XLSX/GSheet)"] --> VAL
    S3["Workforce Feed (CSV/XLSX/GSheet)"] --> VAL
    S4["Customer Feedback (CSV/XLSX/GSheet)"] --> VAL

    VAL -->|Accepted Records| ANA["Python Analytics Engine (core/analytics.py)"]
    VAL -->|Rejected Records + Reasons| AUD["Audit & Quarantine Inspector"]
    DB[(SQLite Historical DB)] <--> CMP["Period Comparison (core/comparison.py)"]
    ANA --> CMP

    CMP -->|Sanitized KPI JSON| AI["Gemini AI / Offline Mode (ai/ai_analyzer.py)"]
    PRM["System Prompt (prompts/retail_analyst_system_prompt.txt)"] --> AI
    AI --> RV["Pydantic & Grounding Validator (ai/response_validator.py)"]

    RV --> RPT["Report Generators (PDF, HTML, Excel, CSV)"]
    RPT --> DB
    RPT --> APP["Manager Approval Gate (app.py)"]
    APP -->|Approved| EML["SMTP / Gmail Delivery (core/emailer.py)"]
```

## 3. Data Flow Diagram (DFD)

```mermaid
flowchart LR
    U[Store Manager / Scheduler] -->|Triggers Run or Uploads Files| INGEST[Data Ingestion]
    INGEST -->|Raw DataFrames + Metadata| VALID[Schema & Rule Validation]
    VALID -->|Valid Rows| CALC[KPI & Exception Engine]
    VALID -->|Invalid Rows| LOG[(SQLite Audit Trail)]
    CALC -->|Verified JSON Payload| LLM[Gemini 2.5 Flash / Offline Engine]
    LLM -->|Structured JSON Brief| CHECK[Response Grounding Check]
    CHECK -->|Verified Brief| STORE[(SQLite Report History)]
    STORE -->|Rendered Brief| UI[Swiss Brutalist Streamlit UI]
    UI -->|Approval + Recipient| MAIL[SMTP Delivery]
```
