# RETAILPULSE AI — n8n Workflow Documentation

## Overview
`workflow/retailpulse_n8n_workflow.json` implements a 16-node importable n8n workflow mirroring the Python orchestration pipeline (`core/scheduler.py`).

## Node Sequence
1. **01. Schedule Trigger (`0 21 * * *`)** — Runs daily at 21:00.
2. **02–05. Parallel Feed Retrieval** — Google Sheets nodes (`sales`, `inventory`, `staffing`, `feedback`) with `retryOnFail` (3 tries) and `continueOnFail` so missing feeds do not abort pipeline detection.
3. **06. Aggregate 4 Feeds** — Combines incoming items.
4. **07–09. Schema Validation, Dedupe & Quality Score** — JavaScript validation node checking required IDs, duplicate detection, negative/missing stock, valid ratings (`1–5`), completeness %, and `missingFeeds`.
5. **10. Calculate Python-Parity KPIs** — Computes `net_revenue`, `units_sold`, `atv`, `out_of_stock`, `low_stock`, `attendance_pct`, and `average_rating`.
6. **11 & 11b. Gemini AI Narrative + Verification Branch** — Calls Gemini `gemini-3.5-flash-lite` with JSON mode and branches to **12b. Deterministic Fallback Brief** on API/parse failure.
7. **13. Approval Notification** — Sends `PENDING_APPROVAL` alert.
8. **14. Approval Verification Gate** — Blocks **15. Approved Email Delivery** unless `approval_status == "APPROVED"`.
9. **16. Execution Audit Log** — Records final execution status.

## Required External Environment Variables & Credentials
- `GSHEET_SALES_URL`, `GSHEET_INVENTORY_URL`, `GSHEET_STAFFING_URL`, `GSHEET_FEEDBACK_URL`
- `GSHEET_*_WORKSHEET` (optional worksheet names)
- `REPORTING_CURRENCY` (default `INR`)
- `GEMINI_API_KEY`
- `SMTP_USERNAME`, `DEFAULT_RECIPIENT_EMAIL` + n8n SMTP & Google Sheets OAuth2/Service Account credentials

> **Verification Status**: Validated structurally as importable JSON (`json.load` + node/connection schema verified). Live execution in an external n8n server has **not** been run because no external n8n instance or credentials are provisioned here.
