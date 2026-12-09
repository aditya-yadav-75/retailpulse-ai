# RETAILPULSE AI — Numerical Accuracy & Missing-Data Test Documentation (Deliverable 4)

## 1. Automated Verification Summary

- **Pytest Suite**: `19 passed` across 6 test modules (`tests/test_analytics.py`, `tests/test_validation.py`, `tests/test_missing_data.py`, `tests/test_ai_output.py`, `tests/test_workflow.py`, `tests/test_formatting_and_exports.py`).
- **Validation Lab Executable Suite**: `28 / 28 PASS` (`TC01–TC28`) executed programmatically via `core/validation_lab_runner.py`.
- **Excel Test Sheet Artifact**: [retailpulse_validation_test_sheet.xlsx](file:///Users/adityayadav/Downloads/retailpulse-ai/reports/samples/retailpulse_validation_test_sheet.xlsx)

## 2. Numerical Accuracy Test Matrix (TC01–TC08)

| Test ID | Description | Input Condition | Expected Result | Status |
| :--- | :--- | :--- | :--- | :--- |
| TC01 | Total revenue | 2 valid sales rows (190 + 150) on current date | `340.00` | PASS |
| TC02 | Units sold | Quantities 2 and 3 on current date | `5` | PASS |
| TC03 | Average transaction value | `340.00 / 2` unique transactions | `170.00` | PASS |
| TC04 | Revenue growth | Current `340.00` vs Previous `200.00` | `+70.00%` | PASS |
| TC05 | Low-stock detection | 1 low-stock (`4 <= 10`), 1 OOS (`0`), 1 healthy (`30`) | `1 low-stock & 1 out-of-stock` | PASS |
| TC06 | Attendance percentage | 2 Present, 1 Absent, 1 Unknown out of 4 scheduled | `50.00% (1 Absent, 1 Unknown)` | PASS |
| TC07 | Average customer rating | Ratings `[5, 4, 3, 2]` | `3.50` | PASS |
| TC08 | Negative feedback percentage | 1 negative rating (`<=2`) out of 4 records | `25.00%` | PASS |

## 3. Missing-Data, Validation & Platform Test Matrix (TC09–TC28)

| Test ID | Description | Input Condition | Expected Behavior | Status |
| :--- | :--- | :--- | :--- | :--- |
| TC09 | Missing sales report | `sales_df = None` | `sales.available=False`, flagged in `missing_feeds` | PASS |
| TC10 | Missing inventory report | `inventory_df = None` | `inventory.available=False`, never assumes stock=0 | PASS |
| TC11 | Missing staffing report | `staffing_df = None` | `workforce.available=False`, flagged in `missing_feeds` | PASS |
| TC12 | Missing customer feedback | `feedback_df = None` | `feedback.available=False`, blocks sentiment claims | PASS |
| TC13 | Multiple missing reports | 3 of 4 feeds missing | `reliability=INSUFFICIENT`, `can_conclude=False` | PASS |
| TC14 | Empty source file | 0-byte empty file vs header-only 0-row CSV | `Empty` vs `Valid (Zero Records)` | PASS |
| TC15 | Stale source | Inventory timestamp 4 days older than reporting date | `status=Stale` | PASS |
| TC16 | Duplicate transactions | Duplicate `TX-1` injected | `duplicate_records=1`, revenue stays `340.00` | PASS |
| TC17 | Invalid numbers | Negative quantity (`-5`) & negative price (`-10`) | Quarantined in `rejected_df`, revenue unaffected | PASS |
| TC18 | Missing dates | Row with empty `transaction_date` | Rejected and logged with `invalid_date` | PASS |
| TC19 | Previous-period unavailable | Only current date present & no SQLite history | `comparable=False`, `revenue_growth_pct=None` | PASS |
| TC20 | Gemini API unavailable | Empty API key with live mode requested | Graceful fallback to `offline_demo` without crash | PASS |
| TC21 | Indian currency formatting | `125000`, `1250000`, `950` in `INR` | `₹1,25,000.00 \| ₹12,50,000.00 \| ₹950.00` | PASS |
| TC22 | Data quality score calculation | Sales has 3/4 valid (75%); other 3 feeds 100% | Sales completeness `75.0%`, overall `< 100` | PASS |
| TC23 | Inventory velocity threshold | 3 sales days vs 2 sales days history | `velocity_available` True (`>=3d`) vs False (`<3d`) | PASS |
| TC24 | Workforce check-in/out guard | `check_out` (`09:00`) earlier than `check_in` (`17:00`) | Quarantined in `rejected_df` (`rejected_count=1`) | PASS |
| TC25 | Approval lifecycle transition | Generated report -> Approve -> Deliver | `PENDING_APPROVAL -> DELIVERED`, unapproved blocked | PASS |
| TC26 | Duplicate email prevention | Attempt second send on already-delivered report | Blocked with duplicate delivery message | PASS |
| TC27 | 8-Sheet Excel export | Generate workbook from validated bundle | All 8 worksheets present with Excel formulas | PASS |
| TC28 | SQLite approval audit history | Query `report_approval_history` for generated report | `>= 3` lifecycle audit rows persisted | PASS |
