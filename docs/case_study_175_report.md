# RETAILPULSE AI — Case Study 175 Complete Academic Report

**Institution**: ITM Skills University  
**Course**: AI and Prompt Engineering (B.Tech Computer Science and Engineering, Semester II)  
**Case Study**: 175  
**Project**: RETAILPULSE AI — *Intelligence Behind Every Operation*

---

## 1. Project Overview
RETAILPULSE AI is an operational intelligence system that consolidates daily Sales, Inventory, Workforce, and Customer Feedback reports into an audited, INR-denominated, data-grounded daily management brief.

## 2. Original Problem Statement
A store manager wants a daily operational brief from sales, inventory, staffing, and customer feedback summaries. Build a workflow that consolidates data and explains key changes.

## 3. Objectives
1. Schedule a daily workflow and retrieve authorized source reports.
2. Calculate totals and changes with code or spreadsheet formulas.
3. Prompt the AI to explain patterns only from the supplied figures.
4. Flag missing feeds and avoid drawing conclusions from incomplete data.

## 4. Existing Problem Analysis
Manual daily reporting across spreadsheets causes delayed exception visibility, silent calculation errors from duplicate or corrupted rows, and inconsistent narrative summaries. Conversely, naive LLM usage without deterministic pre-calculation risks hallucinated revenue figures, fabricated explanations for missing feeds, and prompt-injection exposure from untrusted customer reviews.

## 5. Proposed Solution
RETAILPULSE AI enforces the architectural separation: **Code Calculates. AI Interprets. Validation Verifies. Humans Approve.** Python handles ingestion, validation, data quality scoring, KPI arithmetic, inventory velocity, and period comparisons; Google Gemini (`google-genai`) interprets only sanitized, validated JSON under strict grounding constraints; APScheduler automates execution; and managers approve reports (`DRAFT → PENDING_APPROVAL → APPROVED → DELIVERED`) before SMTP email delivery.

## 6. Technology Stack
- **Interface & Visualization**: Streamlit, Custom Swiss Brutalist CSS (`#F3F1EB` / `#0C0C0C`), Plotly, Jinja2 HTML templates
- **Backend & Validation**: Python 3.12, Pandas, NumPy, Pydantic, SQLite (with additive migrations & indexes)
- **AI Integration**: Official Google Gen AI SDK (`google-genai`), structured JSON output, timeouts, exponential backoff, connectivity testing, deterministic offline fallback
- **Automation & Reporting**: APScheduler, n8n workflow template, ReportLab 4-page PDF (with Unicode `₹` font support & vector charts), OpenPyXL 8-sheet Excel with formulas, SMTP/Gmail, Google Sheets (`gspread`)
- **Testing**: Pytest + live executable Validation Lab (`TC01–TC28`)

## 7. System Architecture & 8. Data Flow Diagram
See [architecture.md](file:///Users/adityayadav/Downloads/retailpulse-ai/docs/architecture.md).

## 9. Workflow Diagram
See [workflow.md](file:///Users/adityayadav/Downloads/retailpulse-ai/docs/workflow.md).

## 10. Dataset Descriptions, 11. Validation Methodology & 12. KPI Formulas
See [data_dictionary.md](file:///Users/adityayadav/Downloads/retailpulse-ai/docs/data_dictionary.md).

## 13. Prompt Engineering & 14. AI Integration Methodology
See [prompt_documentation.md](file:///Users/adityayadav/Downloads/retailpulse-ai/docs/prompt_documentation.md) and `prompts/retail_analyst_system_prompt.txt`.

## 15. Sample Daily Report (Deliverable 3)
Generated from the 7-day INR-denominated synthetic demonstration dataset (`is_synthetic_demo=True`, currency `INR`, reporting date `2026-12-09`, Report ID `RPT-20261209-B58FE6`):
- **Sales**: Net revenue `₹93,673.00`, `17` unique transactions, `32` units sold (4 invalid/duplicate rows quarantined).
- **Data Quality Score**: `96.56 / 100` (`PARTIAL` due to intentional test anomalies in demo data).
- Sample artifacts saved in `reports/samples/`: `sample_daily_brief.pdf`, `sample_daily_brief.html`, `sample_daily_brief.xlsx` (8 worksheets with Excel formulas), `sample_daily_brief_kpis.csv`.

## 16. Numerical Accuracy & 17. Missing-Data Testing
See [test_documentation.md](file:///Users/adityayadav/Downloads/retailpulse-ai/docs/test_documentation.md) and `reports/samples/retailpulse_validation_test_sheet.xlsx`. All 28 Validation Lab cases (`TC01–TC28`) and all 19 Pytest tests passed.

## 18. Limitations
- Local APScheduler requires either the Streamlit service or `run_scheduler.py` running on the host machine.
- Live Gemini generation, SMTP email dispatch, and Google Sheets retrieval require external user-configured credentials (verified offline demonstration mode and local CSV/XLSX flows work independently).
- Expected shift minimum headcounts are optional; when unconfigured, staffing shortages are not inferred from absences alone.

## 19. Future Scope
- Deploying the n8n workflow (`workflow/retailpulse_n8n_workflow.json`) on a cloud n8n server with POS webhook triggers.
- Adding multi-store tenant support and role-based authentication.

## 20. Conclusion
RETAILPULSE AI satisfies all four mandatory academic deliverables of Case Study 175 while delivering INR financial consistency, transparent data quality scoring, grounded AI insights, and a Swiss Brutalist operational interface.
