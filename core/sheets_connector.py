"""Optional Google Sheets connector for RETAILPULSE AI.

Supports BOTH local service-account JSON file paths AND cloud environment /
Streamlit Secrets dictionaries (`get_google_service_account_dict()`), with
configurable worksheet names, connection testing, permission error handling,
and rate-limit retries.
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from config.settings import get_google_service_account_dict
from core.security import redact_secrets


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


def _build_gspread_client(
    service_account_json_path: Optional[str] = None,
    service_account_dict: Optional[Dict[str, Any]] = None,
) -> Tuple[Optional[Any], Optional[str]]:
    import gspread

    creds_dict = service_account_dict or get_google_service_account_dict()
    if creds_dict:
        try:
            return gspread.service_account_from_dict(creds_dict), None
        except Exception as exc:
            return None, redact_secrets(f"Invalid Google service account secret structure: {exc}")

    if service_account_json_path and Path(service_account_json_path).exists():
        try:
            return gspread.service_account(filename=service_account_json_path), None
        except Exception as exc:
            return None, redact_secrets(f"Unable to load Google service account JSON file: {exc}")

    return (
        None,
        "Google Sheets credentials are not configured. Set `GOOGLE_SERVICE_ACCOUNT_JSON` (local file) "
        "or `gcp_service_account` / `GOOGLE_SERVICE_ACCOUNT_JSON_CONTENT` (cloud secrets), "
        "or upload CSV/XLSX files locally.",
    )


def load_from_google_sheet(
    sheet_url_or_id: str,
    service_account_json_path: Optional[str] = None,
    worksheet_name: Optional[str] = None,
    service_account_dict: Optional[Dict[str, Any]] = None,
    max_retries: int = 2,
) -> Tuple[Optional[pd.DataFrame], Optional[str]]:
    """Fetch a worksheet into a pandas DataFrame with permission & rate-limit handling."""
    if not sheet_url_or_id or not sheet_url_or_id.strip():
        return None, "No Google Sheet URL or ID configured."

    gc, cred_err = _build_gspread_client(service_account_json_path, service_account_dict)
    if cred_err or gc is None:
        return None, cred_err

    last_exc: Optional[Exception] = None
    for attempt in range(1, max_retries + 2):
        try:
            import gspread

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
            msg_lower = str(exc).lower()
            if "permission" in msg_lower or "403" in msg_lower:
                return (
                    None,
                    "Permission denied accessing Google Sheet. Share the spreadsheet with the "
                    "service account client_email (Viewer/Editor access).",
                )
            if _is_rate_limit_exception(exc) and attempt <= max_retries:
                time.sleep(2.0 * attempt)
                continue
            break

    return None, redact_secrets(f"Google Sheets retrieval failed: {last_exc}")


def test_gsheet_connection(
    sheet_url_or_id: str,
    service_account_json_path: Optional[str],
    worksheet_name: Optional[str] = None,
    service_account_dict: Optional[Dict[str, Any]] = None,
) -> Tuple[bool, int, List[str], str]:
    """Verify Google Sheets credentials, spreadsheet ID, and worksheet reachability."""
    df, err = load_from_google_sheet(
        sheet_url_or_id=sheet_url_or_id,
        service_account_json_path=service_account_json_path,
        worksheet_name=worksheet_name,
        service_account_dict=service_account_dict,
        max_retries=1,
    )
    if err:
        return False, 0, [], err
    assert df is not None
    cols = [str(c) for c in df.columns]
    return True, len(df), cols, f"Connected successfully ({len(df)} row(s), {len(cols)} column(s))."
