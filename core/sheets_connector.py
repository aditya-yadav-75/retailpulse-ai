"""Optional Google Sheets connector for RETAILPULSE AI.

Supports service-account authentication, configurable worksheet names,
connection testing, missing-sheet detection, and rate-limit retry handling.
Never exposes service account credentials.
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import List, Optional, Tuple

import pandas as pd


def extract_spreadsheet_id(url_or_id: str) -> str:
    """Extract Google Spreadsheet ID from a URL or return bare ID."""
    text = url_or_id.strip()
    match = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", text)
    if match:
        return match.group(1)
    return text


def _is_rate_limit_exception(exc: Exception) -> bool:
    txt = str(exc).lower()
    return "429" in txt or "quota" in txt or "rate limit" in txt


def load_from_google_sheet(
    sheet_url_or_id: str,
    service_account_json_path: Optional[str] = None,
    worksheet_name: Optional[str] = None,
    max_retries: int = 2,
) -> Tuple[Optional[pd.DataFrame], Optional[str]]:
    """Fetch a worksheet into a pandas DataFrame with rate-limit retry."""
    if not sheet_url_or_id or not sheet_url_or_id.strip():
        return None, "No Google Sheet URL or ID configured."

    if not service_account_json_path or not Path(service_account_json_path).exists():
        return (
            None,
            "Google Sheets service account JSON is not configured or file does not exist. "
            "Configure it in Settings or upload a local CSV/XLSX file instead.",
        )

    last_exc: Optional[Exception] = None
    for attempt in range(1, max_retries + 2):
        try:
            import gspread

            gc = gspread.service_account(filename=service_account_json_path)
            sheet_id = extract_spreadsheet_id(sheet_url_or_id)
            spreadsheet = gc.open_by_key(sheet_id)
            if worksheet_name and worksheet_name.strip():
                try:
                    worksheet = spreadsheet.worksheet(worksheet_name.strip())
                except gspread.WorksheetNotFound:
                    return None, f"Worksheet '{worksheet_name.strip()}' was not found in spreadsheet '{sheet_id}'."
            else:
                worksheet = spreadsheet.sheet1

            records = worksheet.get_all_records()
            if not records:
                headers = worksheet.row_values(1)
                if not headers:
                    return pd.DataFrame(), None
                return pd.DataFrame(columns=headers), None
            return pd.DataFrame(records), None
        except Exception as exc:
            last_exc = exc
            if _is_rate_limit_exception(exc) and attempt <= max_retries:
                time.sleep(2.0 * attempt)
                continue
            break

    return None, f"Google Sheets retrieval failed: {last_exc}"


def test_gsheet_connection(
    sheet_url_or_id: str,
    service_account_json_path: Optional[str],
    worksheet_name: Optional[str] = None,
) -> Tuple[bool, int, List[str], str]:
    """Verify Google Sheets credentials, spreadsheet ID, and worksheet reachability."""
    df, err = load_from_google_sheet(
        sheet_url_or_id=sheet_url_or_id,
        service_account_json_path=service_account_json_path,
        worksheet_name=worksheet_name,
        max_retries=1,
    )
    if err:
        return False, 0, [], err
    assert df is not None
    cols = [str(c) for c in df.columns]
    return True, len(df), cols, f"Connected successfully ({len(df)} row(s), {len(cols)} column(s))."
