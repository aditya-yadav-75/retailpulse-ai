# RETAILPULSE AI — Daily Briefing Workflow (Deliverable 1)

## 1. Fifteen-Step Operational Sequence

Implemented in `core/scheduler.py` (`execute_daily_workflow`) and represented in `workflow/retailpulse_n8n_workflow.json`:

| Step | Stage | Module | Behavior |
| :--- | :--- | :--- | :--- |
| `01` | Trigger | `core/scheduler.py` / `run_scheduler.py` | Manual click in UI or APScheduler CronTrigger (default `21:00` local time). |
| `02` | Source Retrieval | `core/data_loader.py` / `core/sheets_connector.py` | Loads uploaded files, demo CSVs, or configured Google Sheets. |
| `03` | Source Verification | `core/validator.py` | Verifies presence of all 4 slots (Sales, Inventory, Staffing, Feedback). |
| `04` | Timestamp & Date Check | `core/validator.py` | Checks `source_timestamp` and record dates against `stale_threshold_hours`. |
| `05` | Missing/Incomplete Detection | `core/validator.py` | Distinguishes Missing, Empty, Valid (Zero Records), Incomplete, Stale, Invalid, Processing Failed. |
| `06` | Record Separation | `core/validator.py` | Splits `accepted_df` and `rejected_df` without silent deletion. |
| `07` | Python KPI Calculation | `core/analytics.py` | Computes revenue, units, ATV, ASP, stock alerts, attendance %, ratings, themes. |
| `08` | Period Comparison | `core/comparison.py` | Compares against previous valid date or historical SQLite snapshot. |
| `09` | AI Input Serialization | `ai/ai_analyzer.py` | Builds sanitized JSON without credentials or unnecessary PII. |
| `10` | AI Narrative Generation | `ai/gemini_client.py` / `ai/ai_analyzer.py` | Calls `google-genai` with structured schema or runs explicit Offline Demo Mode. |
| `11` | AI Output Validation | `ai/response_validator.py` | Validates JSON via Pydantic and checks missing-feed/demo-data grounding; retries once on failure. |
| `12` | Report Generation | `reports/pdf_generator.py`, `reports/html_generator.py` | Produces 4-page ReportLab PDF and Jinja2 HTML editorial brief. |
| `13` | Historical Persistence | `core/database.py` | Writes immutable KPI snapshot, source metadata, report JSON, and execution log to SQLite. |
| `14` | Manager Approval Gate | `modules/daily_brief.py` | Stages report as `PENDING_APPROVAL` for human review. |
| `15` | Delivery | `core/emailer.py` | Enables SMTP/Gmail dispatch only when `approval_status == 'APPROVED'` and recipient is configured. |

## 2. Workflow Diagram

```mermaid
flowchart TD
    T01["01. Schedule Trigger (21:00) or Manual Run"] --> T02["02. Retrieve 4 Authorized Sources"]
    T02 --> T03["03-05. Validate Schemas, Timestamps & Missing Feeds"]
    T03 --> T06["06. Quarantine Rejected Records"]
    T06 --> T07["07. Calculate KPIs in Python"]
    T07 --> T08["08. Compare Previous Valid Period"]
    T08 --> T09["09. Build Sanitized AI Input JSON"]
    T09 --> T10{"10. Live Gemini or Offline Mode?"}
    T10 -->|Gemini API| T10A["google-genai Structured JSON"]
    T10 -->|Offline Demo| T10B["Deterministic Rule Engine"]
    T10A --> T11["11. Pydantic + Grounding Validation"]
    T11 -->|Fail| T11R["Controlled Retry -> Fallback Error State"]
    T11 -->|Pass| T12["12. Generate 4-Page PDF & HTML"]
    T10B --> T12
    T11R --> T12
    T12 --> T13["13. Save Snapshot, Report & Logs in SQLite"]
    T13 --> T14{"14. Manager Approves?"}
    T14 -->|Pending| WAIT["Hold in History"]
    T14 -->|Approved| T15["15. Dispatch via Configured SMTP"]
```

## 3. Local Execution Limitations

- **APScheduler In-App**: Runs inside the Streamlit process while `streamlit run app.py` is alive.
- **Headless Local Service (`run_scheduler.py`)**: Provided so scheduled 9:00 PM execution does not require an open browser tab, though the host machine must remain powered on.
- **n8n Export (`workflow/retailpulse_n8n_workflow.json`)**: Represents the production-equivalent workflow topology for import into an external n8n instance; external n8n execution is not active unless deployed separately.
