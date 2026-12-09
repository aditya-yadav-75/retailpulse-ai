"""Reusable Data Validation & Reliability Engine for RETAILPULSE AI.

Validates Sales, Inventory, Workforce, and Customer Feedback feeds without
silently discarding invalid records. Computes deterministic source-level
completeness percentages, data quality scores, reliability classifications,
ingestion timestamps, and corrective recommendations.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Dict, List, Optional, Tuple

import pandas as pd

from core.models import (
    ReliabilityClassification,
    SourceMetadata,
    SourceName,
    SourceStatus,
    ValidationIssue,
)

REQUIRED_COLUMNS: Dict[SourceName, List[str]] = {
    SourceName.SALES: [
        "transaction_id",
        "transaction_date",
        "product_id",
        "product_name",
        "category",
        "quantity",
        "unit_price",
        "discount",
        "total_amount",
        "payment_method",
    ],
    SourceName.INVENTORY: [
        "product_id",
        "product_name",
        "category",
        "available_stock",
        "reorder_level",
        "maximum_stock",
        "unit_cost",
        "last_updated",
    ],
    SourceName.STAFFING: [
        "employee_id",
        "employee_name",
        "department",
        "shift",
        "scheduled_date",
        "attendance_status",
        "check_in",
        "check_out",
        "hours_worked",
    ],
    SourceName.FEEDBACK: [
        "feedback_id",
        "feedback_date",
        "customer_rating",
        "feedback_text",
        "product_id",
        "category",
        "channel",
    ],
}

TIME_HHMM_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?$")


class ValidationResult:
    """Container pairing SourceMetadata with accepted and rejected DataFrames."""

    def __init__(
        self,
        metadata: SourceMetadata,
        accepted_df: pd.DataFrame,
        rejected_df: pd.DataFrame,
    ) -> None:
        self.metadata = metadata
        self.accepted_df = accepted_df
        self.rejected_df = rejected_df


def _parse_date_safe(value: object) -> Optional[pd.Timestamp]:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip()
    if not text or text.lower() in {"nan", "nat", "none", "null"}:
        return None
    try:
        ts = pd.to_datetime(text, errors="coerce")
        if pd.isna(ts):
            return None
        return ts
    except Exception:
        return None


def _parse_hhmm_minutes(value: object) -> Optional[int]:
    if _is_missing_val(value):
        return None
    text = str(value).strip()
    m = TIME_HHMM_RE.match(text)
    if not m:
        return -1  # explicitly invalid format
    return int(m.group(1)) * 60 + int(m.group(2))


def _is_missing_val(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and pd.isna(value):
        return True
    text = str(value).strip()
    return text == "" or text.lower() in {"nan", "nat", "none", "null"}


def _detect_synthetic_flag(df: pd.DataFrame) -> bool:
    if "is_synthetic_demo" in df.columns:
        vals = df["is_synthetic_demo"].astype(str).str.lower().isin({"true", "1", "yes"})
        if vals.any():
            return True
    if "data_origin" in df.columns:
        if df["data_origin"].astype(str).str.lower().str.contains("synthetic|demo").any():
            return True
    return False


def _map_status_to_reliability(status: SourceStatus) -> ReliabilityClassification:
    mapping = {
        SourceStatus.VALIDATED: ReliabilityClassification.COMPLETE,
        SourceStatus.VALID_ZERO_RECORDS: ReliabilityClassification.COMPLETE,
        SourceStatus.INCOMPLETE: ReliabilityClassification.PARTIAL,
        SourceStatus.STALE: ReliabilityClassification.STALE,
        SourceStatus.INVALID: ReliabilityClassification.INVALID,
        SourceStatus.EMPTY: ReliabilityClassification.INVALID,
        SourceStatus.MISSING: ReliabilityClassification.MISSING,
        SourceStatus.PROCESSING_FAILED: ReliabilityClassification.PROCESSING_FAILED,
        SourceStatus.UPLOADED: ReliabilityClassification.PARTIAL,
    }
    return mapping.get(status, ReliabilityClassification.INVALID)


def _compute_quality_metrics(
    status: SourceStatus,
    record_count: int,
    accepted_count: int,
    is_stale: bool,
    warnings: List[str],
) -> Tuple[float, float]:
    """Deterministically compute (completeness_pct, data_quality_score)."""
    if status in {
        SourceStatus.MISSING,
        SourceStatus.EMPTY,
        SourceStatus.INVALID,
        SourceStatus.PROCESSING_FAILED,
    }:
        return 0.0, 0.0

    if status == SourceStatus.VALID_ZERO_RECORDS or record_count == 0:
        return 100.0, 100.0

    completeness = round((accepted_count / record_count) * 100.0, 2)
    score = completeness
    if is_stale:
        score -= 15.0
    if warnings and status == SourceStatus.INCOMPLETE and accepted_count == record_count:
        score -= 5.0
    score = round(max(0.0, min(100.0, score)), 2)
    return completeness, score


def _base_missing_or_empty_check(
    source_name: SourceName,
    df: Optional[pd.DataFrame],
    file_name: Optional[str],
    source_timestamp: Optional[str],
    reporting_date: Optional[str],
    upload_date: Optional[str],
    processing_failed_error: Optional[str] = None,
    is_empty_file: bool = False,
) -> Optional[ValidationResult]:
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if processing_failed_error:
        meta = SourceMetadata(
            source_name=source_name,
            file_name=file_name,
            upload_date=upload_date or now_str,
            reporting_period=reporting_date,
            source_timestamp=source_timestamp,
            last_processing_time=now_str,
            last_attempted_ingestion_at=now_str,
            last_successful_ingestion_at=None,
            completeness_pct=0.0,
            data_quality_score=0.0,
            status=SourceStatus.PROCESSING_FAILED,
            reliability_classification=ReliabilityClassification.PROCESSING_FAILED,
            errors=[processing_failed_error],
            recommended_actions=[f"Verify {source_name.value} file encoding/format and re-upload."],
        )
        return ValidationResult(meta, pd.DataFrame(), pd.DataFrame())

    if df is None:
        meta = SourceMetadata(
            source_name=source_name,
            file_name=file_name,
            upload_date=upload_date,
            reporting_period=reporting_date,
            source_timestamp=source_timestamp,
            last_processing_time=now_str,
            last_attempted_ingestion_at=now_str,
            last_successful_ingestion_at=None,
            completeness_pct=0.0,
            data_quality_score=0.0,
            status=SourceStatus.MISSING,
            reliability_classification=ReliabilityClassification.MISSING,
            errors=[f"{source_name.value.title()} source feed is missing."],
            recommended_actions=[f"Upload or connect the {source_name.value} source feed."],
        )
        return ValidationResult(meta, pd.DataFrame(), pd.DataFrame())

    if is_empty_file or (len(df.columns) == 0):
        meta = SourceMetadata(
            source_name=source_name,
            file_name=file_name,
            upload_date=upload_date or now_str,
            reporting_period=reporting_date,
            source_timestamp=source_timestamp,
            last_processing_time=now_str,
            last_attempted_ingestion_at=now_str,
            last_successful_ingestion_at=None,
            completeness_pct=0.0,
            data_quality_score=0.0,
            status=SourceStatus.EMPTY,
            reliability_classification=ReliabilityClassification.INVALID,
            errors=[f"{source_name.value.title()} file is empty (0 bytes or no headers)."],
            recommended_actions=[f"Export a non-empty {source_name.value} file with header columns."],
        )
        return ValidationResult(meta, pd.DataFrame(), pd.DataFrame())

    df_cols = [str(c).strip() for c in df.columns]
    required = REQUIRED_COLUMNS[source_name]
    missing_cols = [c for c in required if c not in df_cols]
    if missing_cols:
        meta = SourceMetadata(
            source_name=source_name,
            file_name=file_name,
            upload_date=upload_date or now_str,
            reporting_period=reporting_date,
            source_timestamp=source_timestamp,
            last_processing_time=now_str,
            last_attempted_ingestion_at=now_str,
            last_successful_ingestion_at=None,
            record_count=len(df),
            rejected_count=len(df),
            completeness_pct=0.0,
            data_quality_score=0.0,
            status=SourceStatus.INVALID,
            reliability_classification=ReliabilityClassification.INVALID,
            missing_fields=missing_cols,
            is_synthetic_demo=_detect_synthetic_flag(df),
            errors=[
                f"Missing required columns for {source_name.value}: {', '.join(missing_cols)}"
            ],
            recommended_actions=[
                f"Add missing column(s) [{', '.join(missing_cols)}] to {source_name.value} source."
            ],
        )
        rejected = df.copy()
        rejected["rejection_reason"] = f"Missing required columns: {', '.join(missing_cols)}"
        return ValidationResult(meta, pd.DataFrame(columns=df.columns), rejected)

    if len(df) == 0:
        meta = SourceMetadata(
            source_name=source_name,
            file_name=file_name,
            upload_date=upload_date or now_str,
            reporting_period=reporting_date,
            source_timestamp=source_timestamp,
            last_processing_time=now_str,
            last_attempted_ingestion_at=now_str,
            last_successful_ingestion_at=now_str,
            record_count=0,
            accepted_count=0,
            rejected_count=0,
            completeness_pct=100.0,
            data_quality_score=100.0,
            status=SourceStatus.VALID_ZERO_RECORDS,
            reliability_classification=ReliabilityClassification.COMPLETE,
            is_synthetic_demo=_detect_synthetic_flag(df),
            warnings=[f"{source_name.value.title()} source has valid headers but zero records."],
        )
        return ValidationResult(
            meta,
            df.copy(),
            pd.DataFrame(columns=list(df.columns) + ["rejection_reason"]),
        )

    return None


def _finalize_status(
    record_count: int,
    accepted_count: int,
    rejected_count: int,
    is_stale: bool,
    warnings: List[str],
) -> SourceStatus:
    if record_count > 0 and accepted_count == 0:
        return SourceStatus.INVALID
    if is_stale:
        return SourceStatus.STALE
    if rejected_count > 0 or warnings:
        return SourceStatus.INCOMPLETE
    return SourceStatus.VALIDATED


def validate_sales(
    df: Optional[pd.DataFrame],
    file_name: Optional[str] = None,
    source_timestamp: Optional[str] = None,
    reporting_date: Optional[str] = None,
    upload_date: Optional[str] = None,
    stale_threshold_hours: int = 36,
    processing_failed_error: Optional[str] = None,
    is_empty_file: bool = False,
    strict_total_check: bool = True,
) -> ValidationResult:
    """Validate sales transactions dataset."""
    early = _base_missing_or_empty_check(
        SourceName.SALES,
        df,
        file_name,
        source_timestamp,
        reporting_date,
        upload_date,
        processing_failed_error,
        is_empty_file,
    )
    if early is not None:
        return early

    assert df is not None
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    issues: List[ValidationIssue] = []
    warnings: List[str] = []
    errors: List[str] = []
    rec_actions: List[str] = []

    seen_ids: set[str] = set()
    duplicate_count = 0
    accepted_rows: List[int] = []
    rejected_records: List[Tuple[int, str]] = []
    has_tx_type = "transaction_type" in df.columns

    for idx, row in df.iterrows():
        row_reasons: List[str] = []
        tx_id = "" if _is_missing_val(row["transaction_id"]) else str(row["transaction_id"]).strip()

        if not tx_id:
            row_reasons.append("Missing transaction_id")
            issues.append(ValidationIssue(row_index=int(idx), field="transaction_id", issue_type="missing_id", message="Missing transaction_id"))
        elif tx_id in seen_ids:
            duplicate_count += 1
            row_reasons.append(f"Duplicate transaction_id '{tx_id}'")
            issues.append(ValidationIssue(row_index=int(idx), record_id=tx_id, field="transaction_id", issue_type="duplicate_id", message=f"Duplicate transaction_id '{tx_id}'"))
        else:
            seen_ids.add(tx_id)

        tx_date = _parse_date_safe(row["transaction_date"])
        if tx_date is None:
            row_reasons.append("Invalid or missing transaction_date")
            issues.append(ValidationIssue(row_index=int(idx), record_id=tx_id or None, field="transaction_date", issue_type="invalid_date", message="Invalid or missing transaction_date"))

        if _is_missing_val(row["product_id"]) or _is_missing_val(row["product_name"]):
            row_reasons.append("Missing product_id or product_name")
            issues.append(ValidationIssue(row_index=int(idx), record_id=tx_id or None, field="product_id", issue_type="missing_field", message="Missing product_id or product_name"))

        tx_type = str(row["transaction_type"]).strip().lower() if has_tx_type and not _is_missing_val(row["transaction_type"]) else "sale"
        is_refund = tx_type in {"refund", "return", "cancellation", "cancelled"}

        qty = pd.to_numeric(row["quantity"], errors="coerce")
        unit_price = pd.to_numeric(row["unit_price"], errors="coerce")
        discount = pd.to_numeric(row["discount"], errors="coerce")
        total_amount = pd.to_numeric(row["total_amount"], errors="coerce")

        if is_refund:
            # Explicit refund/cancellation row: quantity may be negative or positive, but non-zero
            if pd.isna(qty) or qty == 0:
                row_reasons.append("Invalid zero/NaN refund quantity")
                issues.append(ValidationIssue(row_index=int(idx), record_id=tx_id or None, field="quantity", issue_type="invalid_quantity", message=f"Invalid refund quantity: {row['quantity']}"))
            if pd.isna(unit_price) or unit_price < 0:
                row_reasons.append("Invalid or negative unit_price")
                issues.append(ValidationIssue(row_index=int(idx), record_id=tx_id or None, field="unit_price", issue_type="invalid_price", message=f"Invalid unit_price: {row['unit_price']}"))
            if pd.isna(total_amount):
                row_reasons.append("Invalid refund total_amount")
                issues.append(ValidationIssue(row_index=int(idx), record_id=tx_id or None, field="total_amount", issue_type="invalid_total", message=f"Invalid refund total_amount: {row['total_amount']}"))
        else:
            if pd.isna(qty) or qty <= 0:
                row_reasons.append("Invalid or non-positive quantity")
                issues.append(ValidationIssue(row_index=int(idx), record_id=tx_id or None, field="quantity", issue_type="invalid_quantity", message=f"Invalid quantity: {row['quantity']}"))

            if pd.isna(unit_price) or unit_price < 0:
                row_reasons.append("Invalid or negative unit_price")
                issues.append(ValidationIssue(row_index=int(idx), record_id=tx_id or None, field="unit_price", issue_type="invalid_price", message=f"Invalid unit_price: {row['unit_price']}"))

            if pd.isna(discount) or discount < 0:
                row_reasons.append("Invalid or negative discount")
                issues.append(ValidationIssue(row_index=int(idx), record_id=tx_id or None, field="discount", issue_type="invalid_discount", message=f"Invalid discount: {row['discount']}"))

            if pd.isna(total_amount) or total_amount < 0:
                row_reasons.append("Invalid or negative total_amount")
                issues.append(ValidationIssue(row_index=int(idx), record_id=tx_id or None, field="total_amount", issue_type="invalid_total", message=f"Invalid total_amount: {row['total_amount']}"))
            elif strict_total_check and not (pd.isna(qty) or pd.isna(unit_price) or pd.isna(discount)):
                expected_total = round(float(qty) * float(unit_price) - float(discount), 2)
                if abs(float(total_amount) - expected_total) > 0.05:
                    row_reasons.append(f"Inconsistent total_amount ({total_amount} != {expected_total})")
                    issues.append(ValidationIssue(row_index=int(idx), record_id=tx_id or None, field="total_amount", issue_type="inconsistent_total", message=f"total_amount {total_amount} does not match expected {expected_total}"))

        if row_reasons:
            rejected_records.append((int(idx), "; ".join(row_reasons)))
        else:
            accepted_rows.append(int(idx))

    accepted_df = df.loc[accepted_rows].copy() if accepted_rows else pd.DataFrame(columns=df.columns)
    if not accepted_df.empty:
        accepted_df["quantity"] = pd.to_numeric(accepted_df["quantity"]).astype(int)
        accepted_df["unit_price"] = pd.to_numeric(accepted_df["unit_price"]).astype(float)
        accepted_df["discount"] = pd.to_numeric(accepted_df["discount"]).astype(float)
        accepted_df["total_amount"] = pd.to_numeric(accepted_df["total_amount"]).astype(float)
        accepted_df["transaction_date_parsed"] = pd.to_datetime(accepted_df["transaction_date"]).dt.strftime("%Y-%m-%d")
        if has_tx_type:
            accepted_df["transaction_type_norm"] = accepted_df["transaction_type"].fillna("Sale").astype(str).str.strip().str.title()
        else:
            accepted_df["transaction_type_norm"] = "Sale"

    if rejected_records:
        rej_indices = [r[0] for r in rejected_records]
        rejected_df = df.loc[rej_indices].copy()
        rejected_df["rejection_reason"] = [r[1] for r in rejected_records]
    else:
        rejected_df = pd.DataFrame(columns=list(df.columns) + ["rejection_reason"])

    is_stale = False
    if source_timestamp and reporting_date:
        src_ts = _parse_date_safe(source_timestamp)
        rep_ts = _parse_date_safe(reporting_date)
        if src_ts is not None and rep_ts is not None:
            age_hours = (rep_ts + pd.Timedelta(hours=23, minutes=59) - src_ts).total_seconds() / 3600.0
            if age_hours > stale_threshold_hours:
                is_stale = True
                warnings.append(
                    f"Sales source timestamp ({source_timestamp}) is {age_hours:.1f}h older than reporting date {reporting_date} (threshold: {stale_threshold_hours}h)."
                )
                rec_actions.append("Re-export fresh sales transactions for the target reporting date.")

    if reporting_date and not accepted_df.empty:
        if reporting_date not in set(accepted_df["transaction_date_parsed"]):
            warnings.append(
                f"Sales feed contains no accepted transactions matching reporting date {reporting_date}."
            )
            rec_actions.append(f"Verify reporting date {reporting_date} or upload sales covering this date.")

    if duplicate_count > 0:
        warnings.append(f"Detected and quarantined {duplicate_count} duplicate transaction_id record(s).")
        rec_actions.append("Deduplicate POS transaction exports by transaction_id.")
    if len(rejected_df) > duplicate_count:
        warnings.append(f"Quarantined {len(rejected_df) - duplicate_count} invalid sales record(s) due to schema/value violations.")
        rec_actions.append("Inspect quarantined sales rows for negative quantities or mismatched totals.")

    status = _finalize_status(len(df), len(accepted_df), len(rejected_df), is_stale, warnings)
    if status == SourceStatus.INVALID:
        errors.append("All sales records failed validation.")

    completeness, dq_score = _compute_quality_metrics(status, len(df), len(accepted_df), is_stale, warnings)
    rel_class = _map_status_to_reliability(status)

    meta = SourceMetadata(
        source_name=SourceName.SALES,
        file_name=file_name,
        upload_date=upload_date or now_str,
        reporting_period=reporting_date,
        source_timestamp=source_timestamp,
        last_processing_time=now_str,
        last_attempted_ingestion_at=now_str,
        last_successful_ingestion_at=now_str if len(accepted_df) > 0 else None,
        record_count=len(df),
        accepted_count=len(accepted_df),
        rejected_count=len(rejected_df),
        completeness_pct=completeness,
        data_quality_score=dq_score,
        status=status,
        reliability_classification=rel_class,
        duplicate_records=duplicate_count,
        is_synthetic_demo=_detect_synthetic_flag(df),
        warnings=warnings,
        errors=errors,
        recommended_actions=rec_actions,
        issues=issues[:200],
    )
    return ValidationResult(meta, accepted_df, rejected_df)


def validate_inventory(
    df: Optional[pd.DataFrame],
    file_name: Optional[str] = None,
    source_timestamp: Optional[str] = None,
    reporting_date: Optional[str] = None,
    upload_date: Optional[str] = None,
    stale_threshold_hours: int = 36,
    processing_failed_error: Optional[str] = None,
    is_empty_file: bool = False,
) -> ValidationResult:
    """Validate inventory snapshot dataset."""
    early = _base_missing_or_empty_check(
        SourceName.INVENTORY,
        df,
        file_name,
        source_timestamp,
        reporting_date,
        upload_date,
        processing_failed_error,
        is_empty_file,
    )
    if early is not None:
        return early

    assert df is not None
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    issues: List[ValidationIssue] = []
    warnings: List[str] = []
    errors: List[str] = []
    rec_actions: List[str] = []

    seen_ids: set[str] = set()
    duplicate_count = 0
    accepted_rows: List[int] = []
    rejected_records: List[Tuple[int, str]] = []
    stale_record_count = 0
    ref_ts = _parse_date_safe(reporting_date) or pd.Timestamp.now()
    ref_end_of_day = ref_ts + pd.Timedelta(hours=23, minutes=59)

    for idx, row in df.iterrows():
        row_reasons: List[str] = []
        pid = "" if _is_missing_val(row["product_id"]) else str(row["product_id"]).strip()

        if not pid:
            row_reasons.append("Missing product_id")
            issues.append(ValidationIssue(row_index=int(idx), field="product_id", issue_type="missing_id", message="Missing product_id"))
        elif pid in seen_ids:
            duplicate_count += 1
            row_reasons.append(f"Duplicate product_id '{pid}'")
            issues.append(ValidationIssue(row_index=int(idx), record_id=pid, field="product_id", issue_type="duplicate_id", message=f"Duplicate product_id '{pid}'"))
        else:
            seen_ids.add(pid)

        if _is_missing_val(row["product_name"]):
            row_reasons.append("Missing product_name")
            issues.append(ValidationIssue(row_index=int(idx), record_id=pid or None, field="product_name", issue_type="missing_field", message="Missing product_name"))

        if _is_missing_val(row["available_stock"]):
            row_reasons.append("Missing available_stock (cannot assume zero)")
            issues.append(ValidationIssue(row_index=int(idx), record_id=pid or None, field="available_stock", issue_type="missing_stock", message="Missing available_stock"))
        else:
            avail = pd.to_numeric(row["available_stock"], errors="coerce")
            if pd.isna(avail) or avail < 0:
                row_reasons.append(f"Invalid or negative available_stock: {row['available_stock']}")
                issues.append(ValidationIssue(row_index=int(idx), record_id=pid or None, field="available_stock", issue_type="invalid_stock", message=f"Invalid available_stock: {row['available_stock']}"))

        reorder = pd.to_numeric(row["reorder_level"], errors="coerce")
        if pd.isna(reorder) or reorder < 0:
            row_reasons.append("Invalid or negative reorder_level")
            issues.append(ValidationIssue(row_index=int(idx), record_id=pid or None, field="reorder_level", issue_type="invalid_reorder", message=f"Invalid reorder_level: {row['reorder_level']}"))

        max_stock = pd.to_numeric(row["maximum_stock"], errors="coerce")
        if pd.isna(max_stock) or max_stock <= 0:
            row_reasons.append("Invalid maximum_stock")
            issues.append(ValidationIssue(row_index=int(idx), record_id=pid or None, field="maximum_stock", issue_type="invalid_max_stock", message=f"Invalid maximum_stock: {row['maximum_stock']}"))

        unit_cost = pd.to_numeric(row["unit_cost"], errors="coerce")
        if pd.isna(unit_cost) or unit_cost < 0:
            row_reasons.append("Invalid or negative unit_cost")
            issues.append(ValidationIssue(row_index=int(idx), record_id=pid or None, field="unit_cost", issue_type="invalid_cost", message=f"Invalid unit_cost: {row['unit_cost']}"))

        last_upd = _parse_date_safe(row["last_updated"])
        if last_upd is None:
            row_reasons.append("Invalid or missing last_updated timestamp")
            issues.append(ValidationIssue(row_index=int(idx), record_id=pid or None, field="last_updated", issue_type="invalid_date", message="Invalid or missing last_updated"))
        else:
            age_hours = (ref_end_of_day - last_upd).total_seconds() / 3600.0
            if age_hours > stale_threshold_hours:
                stale_record_count += 1
                issues.append(
                    ValidationIssue(
                        row_index=int(idx),
                        record_id=pid or None,
                        field="last_updated",
                        issue_type="stale_record",
                        severity="warning",
                        message=f"Inventory record last_updated {row['last_updated']} is {age_hours:.1f}h old.",
                    )
                )

        if row_reasons:
            rejected_records.append((int(idx), "; ".join(row_reasons)))
        else:
            accepted_rows.append(int(idx))

    accepted_df = df.loc[accepted_rows].copy() if accepted_rows else pd.DataFrame(columns=df.columns)
    if not accepted_df.empty:
        accepted_df["available_stock"] = pd.to_numeric(accepted_df["available_stock"]).astype(int)
        accepted_df["reorder_level"] = pd.to_numeric(accepted_df["reorder_level"]).astype(int)
        accepted_df["maximum_stock"] = pd.to_numeric(accepted_df["maximum_stock"]).astype(int)
        accepted_df["unit_cost"] = pd.to_numeric(accepted_df["unit_cost"]).astype(float)
        accepted_df["last_updated_parsed"] = pd.to_datetime(accepted_df["last_updated"])
        accepted_df["is_stale_record"] = accepted_df["last_updated_parsed"].apply(
            lambda ts: ((ref_end_of_day - ts).total_seconds() / 3600.0) > stale_threshold_hours
        )

    if rejected_records:
        rej_indices = [r[0] for r in rejected_records]
        rejected_df = df.loc[rej_indices].copy()
        rejected_df["rejection_reason"] = [r[1] for r in rejected_records]
    else:
        rejected_df = pd.DataFrame(columns=list(df.columns) + ["rejection_reason"])

    is_stale = False
    if source_timestamp and reporting_date:
        src_ts = _parse_date_safe(source_timestamp)
        rep_ts = _parse_date_safe(reporting_date)
        if src_ts is not None and rep_ts is not None:
            age_hours = (rep_ts + pd.Timedelta(hours=23, minutes=59) - src_ts).total_seconds() / 3600.0
            if age_hours > stale_threshold_hours:
                is_stale = True
                warnings.append(
                    f"Inventory source timestamp ({source_timestamp}) exceeds {stale_threshold_hours}h freshness threshold."
                )
                rec_actions.append("Refresh WMS/inventory stock snapshot before relying on stock counts.")

    if not accepted_df.empty and int(accepted_df["is_stale_record"].sum()) == len(accepted_df):
        is_stale = True
        warnings.append("All accepted inventory records exceed the freshness threshold.")
        rec_actions.append("Trigger an inventory sync to update SKU last_updated timestamps.")
    elif stale_record_count > 0:
        warnings.append(f"{stale_record_count} inventory record(s) have stale last_updated timestamps.")

    if duplicate_count > 0:
        warnings.append(f"Rejected {duplicate_count} duplicate product_id record(s).")
        rec_actions.append("Ensure one canonical inventory row per product_id.")
    if len(rejected_df) > duplicate_count:
        warnings.append(f"Quarantined {len(rejected_df) - duplicate_count} invalid inventory record(s).")
        rec_actions.append("Fix negative or missing available_stock entries in the source ERP.")

    status = _finalize_status(len(df), len(accepted_df), len(rejected_df), is_stale, warnings)
    if status == SourceStatus.INVALID:
        errors.append("All inventory records failed validation.")

    completeness, dq_score = _compute_quality_metrics(status, len(df), len(accepted_df), is_stale, warnings)
    rel_class = _map_status_to_reliability(status)

    meta = SourceMetadata(
        source_name=SourceName.INVENTORY,
        file_name=file_name,
        upload_date=upload_date or now_str,
        reporting_period=reporting_date,
        source_timestamp=source_timestamp,
        last_processing_time=now_str,
        last_attempted_ingestion_at=now_str,
        last_successful_ingestion_at=now_str if len(accepted_df) > 0 else None,
        record_count=len(df),
        accepted_count=len(accepted_df),
        rejected_count=len(rejected_df),
        completeness_pct=completeness,
        data_quality_score=dq_score,
        status=status,
        reliability_classification=rel_class,
        duplicate_records=duplicate_count,
        is_synthetic_demo=_detect_synthetic_flag(df),
        warnings=warnings,
        errors=errors,
        recommended_actions=rec_actions,
        issues=issues[:200],
    )
    return ValidationResult(meta, accepted_df, rejected_df)


def validate_staffing(
    df: Optional[pd.DataFrame],
    file_name: Optional[str] = None,
    source_timestamp: Optional[str] = None,
    reporting_date: Optional[str] = None,
    upload_date: Optional[str] = None,
    stale_threshold_hours: int = 36,
    processing_failed_error: Optional[str] = None,
    is_empty_file: bool = False,
) -> ValidationResult:
    """Validate workforce and staffing attendance dataset."""
    early = _base_missing_or_empty_check(
        SourceName.STAFFING,
        df,
        file_name,
        source_timestamp,
        reporting_date,
        upload_date,
        processing_failed_error,
        is_empty_file,
    )
    if early is not None:
        return early

    assert df is not None
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    issues: List[ValidationIssue] = []
    warnings: List[str] = []
    errors: List[str] = []
    rec_actions: List[str] = []

    seen_keys: set[Tuple[str, str, str]] = set()
    duplicate_count = 0
    accepted_rows: List[int] = []
    rejected_records: List[Tuple[int, str]] = []
    unknown_count = 0

    for idx, row in df.iterrows():
        row_reasons: List[str] = []
        emp_id = "" if _is_missing_val(row["employee_id"]) else str(row["employee_id"]).strip()
        sched_date = _parse_date_safe(row["scheduled_date"])
        shift = "" if _is_missing_val(row["shift"]) else str(row["shift"]).strip()

        if not emp_id:
            row_reasons.append("Missing employee_id")
            issues.append(ValidationIssue(row_index=int(idx), field="employee_id", issue_type="missing_id", message="Missing employee_id"))

        if sched_date is None:
            row_reasons.append("Invalid or missing scheduled_date")
            issues.append(ValidationIssue(row_index=int(idx), record_id=emp_id or None, field="scheduled_date", issue_type="invalid_date", message="Invalid or missing scheduled_date"))

        if emp_id and sched_date is not None:
            key = (emp_id, sched_date.strftime("%Y-%m-%d"), shift.lower())
            if key in seen_keys:
                duplicate_count += 1
                row_reasons.append(f"Duplicate staffing assignment ({emp_id}, {key[1]}, {shift})")
                issues.append(ValidationIssue(row_index=int(idx), record_id=emp_id, field="employee_id", issue_type="duplicate_id", message=f"Duplicate shift assignment for {emp_id}"))
            else:
                seen_keys.add(key)

        if _is_missing_val(row["employee_name"]) or _is_missing_val(row["department"]):
            row_reasons.append("Missing employee_name or department")
            issues.append(ValidationIssue(row_index=int(idx), record_id=emp_id or None, field="department", issue_type="missing_field", message="Missing employee_name or department"))

        hours_raw = row["hours_worked"]
        if not _is_missing_val(hours_raw):
            hours = pd.to_numeric(hours_raw, errors="coerce")
            if pd.isna(hours) or hours < 0 or hours > 24:
                row_reasons.append(f"Invalid hours_worked: {hours_raw}")
                issues.append(ValidationIssue(row_index=int(idx), record_id=emp_id or None, field="hours_worked", issue_type="invalid_hours", message=f"Invalid hours_worked: {hours_raw}"))

        # Check-in / Check-out validation
        ci_min = _parse_hhmm_minutes(row["check_in"])
        co_min = _parse_hhmm_minutes(row["check_out"])
        if ci_min == -1:
            row_reasons.append(f"Invalid check_in format '{row['check_in']}' (expected HH:MM)")
            issues.append(ValidationIssue(row_index=int(idx), record_id=emp_id or None, field="check_in", issue_type="invalid_time", message=f"Invalid check_in: {row['check_in']}"))
        if co_min == -1:
            row_reasons.append(f"Invalid check_out format '{row['check_out']}' (expected HH:MM)")
            issues.append(ValidationIssue(row_index=int(idx), record_id=emp_id or None, field="check_out", issue_type="invalid_time", message=f"Invalid check_out: {row['check_out']}"))
        if ci_min is not None and ci_min >= 0 and co_min is not None and co_min >= 0 and co_min <= ci_min:
            row_reasons.append(f"check_out ({row['check_out']}) must be later than check_in ({row['check_in']})")
            issues.append(ValidationIssue(row_index=int(idx), record_id=emp_id or None, field="check_out", issue_type="invalid_time_order", message="check_out earlier than or equal to check_in"))

        status_raw = "" if _is_missing_val(row["attendance_status"]) else str(row["attendance_status"]).strip()
        status_norm = status_raw.lower()
        if status_norm not in {"present", "absent", "late", "half-day", "unknown", ""}:
            row_reasons.append(f"Unrecognized attendance_status '{status_raw}'")
            issues.append(ValidationIssue(row_index=int(idx), record_id=emp_id or None, field="attendance_status", issue_type="invalid_status", message=f"Unrecognized attendance_status: {status_raw}"))
        elif status_norm in {"unknown", ""}:
            unknown_count += 1
            issues.append(
                ValidationIssue(
                    row_index=int(idx),
                    record_id=emp_id or None,
                    field="attendance_status",
                    issue_type="missing_attendance",
                    severity="warning",
                    message=f"Unknown/missing attendance_status for {emp_id}; not counted as absent.",
                )
            )

        if row_reasons:
            rejected_records.append((int(idx), "; ".join(row_reasons)))
        else:
            accepted_rows.append(int(idx))

    accepted_df = df.loc[accepted_rows].copy() if accepted_rows else pd.DataFrame(columns=df.columns)
    if not accepted_df.empty:
        accepted_df["scheduled_date_parsed"] = pd.to_datetime(accepted_df["scheduled_date"]).dt.strftime("%Y-%m-%d")
        accepted_df["attendance_status_norm"] = accepted_df["attendance_status"].apply(
            lambda v: "Unknown" if _is_missing_val(v) else str(v).strip().title()
        )
        accepted_df["hours_worked_num"] = pd.to_numeric(accepted_df["hours_worked"], errors="coerce").fillna(0.0)

    if rejected_records:
        rej_indices = [r[0] for r in rejected_records]
        rejected_df = df.loc[rej_indices].copy()
        rejected_df["rejection_reason"] = [r[1] for r in rejected_records]
    else:
        rejected_df = pd.DataFrame(columns=list(df.columns) + ["rejection_reason"])

    is_stale = False
    if source_timestamp and reporting_date:
        src_ts = _parse_date_safe(source_timestamp)
        rep_ts = _parse_date_safe(reporting_date)
        if src_ts is not None and rep_ts is not None:
            age_hours = (rep_ts + pd.Timedelta(hours=23, minutes=59) - src_ts).total_seconds() / 3600.0
            if age_hours > stale_threshold_hours:
                is_stale = True
                warnings.append(f"Staffing source timestamp ({source_timestamp}) exceeds {stale_threshold_hours}h freshness threshold.")
                rec_actions.append("Sync latest biometric/roster attendance export.")

    if unknown_count > 0:
        warnings.append(f"{unknown_count} employee record(s) have Unknown/missing attendance status and are excluded from Absent count.")
        rec_actions.append("Confirm Unknown shift check-ins with floor supervisors.")
    if duplicate_count > 0:
        warnings.append(f"Rejected {duplicate_count} duplicate staffing record(s).")
        rec_actions.append("Deduplicate shift roster exports per employee/date/shift.")
    if len(rejected_df) > duplicate_count:
        warnings.append(f"Quarantined {len(rejected_df) - duplicate_count} invalid staffing record(s).")
        rec_actions.append("Correct malformed check-in/check-out times or negative hours.")

    status = _finalize_status(len(df), len(accepted_df), len(rejected_df), is_stale, warnings)
    if status == SourceStatus.INVALID:
        errors.append("All staffing records failed validation.")

    completeness, dq_score = _compute_quality_metrics(status, len(df), len(accepted_df), is_stale, warnings)
    rel_class = _map_status_to_reliability(status)

    meta = SourceMetadata(
        source_name=SourceName.STAFFING,
        file_name=file_name,
        upload_date=upload_date or now_str,
        reporting_period=reporting_date,
        source_timestamp=source_timestamp,
        last_processing_time=now_str,
        last_attempted_ingestion_at=now_str,
        last_successful_ingestion_at=now_str if len(accepted_df) > 0 else None,
        record_count=len(df),
        accepted_count=len(accepted_df),
        rejected_count=len(rejected_df),
        completeness_pct=completeness,
        data_quality_score=dq_score,
        status=status,
        reliability_classification=rel_class,
        duplicate_records=duplicate_count,
        is_synthetic_demo=_detect_synthetic_flag(df),
        warnings=warnings,
        errors=errors,
        recommended_actions=rec_actions,
        issues=issues[:200],
    )
    return ValidationResult(meta, accepted_df, rejected_df)


def validate_feedback(
    df: Optional[pd.DataFrame],
    file_name: Optional[str] = None,
    source_timestamp: Optional[str] = None,
    reporting_date: Optional[str] = None,
    upload_date: Optional[str] = None,
    stale_threshold_hours: int = 36,
    processing_failed_error: Optional[str] = None,
    is_empty_file: bool = False,
) -> ValidationResult:
    """Validate customer feedback dataset."""
    early = _base_missing_or_empty_check(
        SourceName.FEEDBACK,
        df,
        file_name,
        source_timestamp,
        reporting_date,
        upload_date,
        processing_failed_error,
        is_empty_file,
    )
    if early is not None:
        return early

    assert df is not None
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    issues: List[ValidationIssue] = []
    warnings: List[str] = []
    errors: List[str] = []
    rec_actions: List[str] = []

    seen_ids: set[str] = set()
    duplicate_count = 0
    accepted_rows: List[int] = []
    rejected_records: List[Tuple[int, str]] = []

    for idx, row in df.iterrows():
        row_reasons: List[str] = []
        fid = "" if _is_missing_val(row["feedback_id"]) else str(row["feedback_id"]).strip()
        if not fid:
            row_reasons.append("Missing feedback_id")
            issues.append(ValidationIssue(row_index=int(idx), field="feedback_id", issue_type="missing_id", message="Missing feedback_id"))
        elif fid in seen_ids:
            duplicate_count += 1
            row_reasons.append(f"Duplicate feedback_id '{fid}'")
            issues.append(ValidationIssue(row_index=int(idx), record_id=fid, field="feedback_id", issue_type="duplicate_id", message=f"Duplicate feedback_id '{fid}'"))
        else:
            seen_ids.add(fid)

        fdate = _parse_date_safe(row["feedback_date"])
        if fdate is None:
            row_reasons.append("Invalid or missing feedback_date")
            issues.append(ValidationIssue(row_index=int(idx), record_id=fid or None, field="feedback_date", issue_type="invalid_date", message="Invalid or missing feedback_date"))

        rating = pd.to_numeric(row["customer_rating"], errors="coerce")
        if pd.isna(rating) or rating < 1 or rating > 5:
            row_reasons.append(f"Invalid customer_rating (must be 1..5): {row['customer_rating']}")
            issues.append(ValidationIssue(row_index=int(idx), record_id=fid or None, field="customer_rating", issue_type="invalid_rating", message=f"Invalid customer_rating: {row['customer_rating']}"))

        if _is_missing_val(row["feedback_text"]):
            row_reasons.append("Missing feedback_text")
            issues.append(ValidationIssue(row_index=int(idx), record_id=fid or None, field="feedback_text", issue_type="missing_field", message="Missing feedback_text"))

        if row_reasons:
            rejected_records.append((int(idx), "; ".join(row_reasons)))
        else:
            accepted_rows.append(int(idx))

    accepted_df = df.loc[accepted_rows].copy() if accepted_rows else pd.DataFrame(columns=df.columns)
    if not accepted_df.empty:
        accepted_df["customer_rating"] = pd.to_numeric(accepted_df["customer_rating"]).astype(float)
        accepted_df["feedback_date_parsed"] = pd.to_datetime(accepted_df["feedback_date"]).dt.strftime("%Y-%m-%d")

    if rejected_records:
        rej_indices = [r[0] for r in rejected_records]
        rejected_df = df.loc[rej_indices].copy()
        rejected_df["rejection_reason"] = [r[1] for r in rejected_records]
    else:
        rejected_df = pd.DataFrame(columns=list(df.columns) + ["rejection_reason"])

    is_stale = False
    if source_timestamp and reporting_date:
        src_ts = _parse_date_safe(source_timestamp)
        rep_ts = _parse_date_safe(reporting_date)
        if src_ts is not None and rep_ts is not None:
            age_hours = (rep_ts + pd.Timedelta(hours=23, minutes=59) - src_ts).total_seconds() / 3600.0
            if age_hours > stale_threshold_hours:
                is_stale = True
                warnings.append(f"Feedback source timestamp ({source_timestamp}) exceeds {stale_threshold_hours}h freshness threshold.")
                rec_actions.append("Pull latest customer feedback export.")

    if duplicate_count > 0:
        warnings.append(f"Rejected {duplicate_count} duplicate feedback_id record(s).")
        rec_actions.append("Deduplicate feedback entries by feedback_id.")
    if len(rejected_df) > duplicate_count:
        warnings.append(f"Quarantined {len(rejected_df) - duplicate_count} invalid feedback record(s).")
        rec_actions.append("Verify customer_rating bounds (1–5) in feedback capture form.")

    status = _finalize_status(len(df), len(accepted_df), len(rejected_df), is_stale, warnings)
    if status == SourceStatus.INVALID:
        errors.append("All customer feedback records failed validation.")

    completeness, dq_score = _compute_quality_metrics(status, len(df), len(accepted_df), is_stale, warnings)
    rel_class = _map_status_to_reliability(status)

    meta = SourceMetadata(
        source_name=SourceName.FEEDBACK,
        file_name=file_name,
        upload_date=upload_date or now_str,
        reporting_period=reporting_date,
        source_timestamp=source_timestamp,
        last_processing_time=now_str,
        last_attempted_ingestion_at=now_str,
        last_successful_ingestion_at=now_str if len(accepted_df) > 0 else None,
        record_count=len(df),
        accepted_count=len(accepted_df),
        rejected_count=len(rejected_df),
        completeness_pct=completeness,
        data_quality_score=dq_score,
        status=status,
        reliability_classification=rel_class,
        duplicate_records=duplicate_count,
        is_synthetic_demo=_detect_synthetic_flag(df),
        warnings=warnings,
        errors=errors,
        recommended_actions=rec_actions,
        issues=issues[:200],
    )
    return ValidationResult(meta, accepted_df, rejected_df)
