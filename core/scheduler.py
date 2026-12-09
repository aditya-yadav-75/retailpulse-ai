"""15-Step Daily Workflow Orchestrator & APScheduler Manager for RETAILPULSE AI.

Workflow sequence:
01 — Trigger (manual or scheduled)
02 — Retrieve authorized source reports
03 — Validate schemas, timestamps, and freshness
04 — Normalize records
05 — Detect duplicates
06 — Quarantine invalid records
07 — Calculate KPIs in Python
08 — Compare reporting periods
09 — Detect operational anomalies
10 — Generate business insights
11 — Generate executive narrative (Gemini or explicit Offline Demo)
12 — Validate AI output
13 — Generate PDF, HTML & Excel reports
14 — Save snapshot, rejected rows, report, and audit logs in SQLite
15 — Stage for manager approval & delivery
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from ai.ai_analyzer import classify_feedback_with_gemini, generate_daily_brief
from config.settings import (
    DEMO_DATA_DIR,
    AppSettings,
    get_gemini_api_key,
    load_settings,
)
from core.analytics import build_analytics_bundle
from core.audit import record_audit_event
from core.data_loader import generate_demo_datasets, load_csv_from_path
from core.database import (
    get_latest_valid_kpi_before,
    list_workflow_executions,
    save_daily_report,
    save_kpi_snapshot,
    save_workflow_execution,
)
from core.models import AnalyticsBundle, StructuredAIBrief, WorkflowExecutionLog
from core.sheets_connector import load_from_google_sheet
from core.validator import (
    ValidationResult,
    validate_feedback,
    validate_inventory,
    validate_sales,
    validate_staffing,
)
from reports.html_generator import save_daily_brief_html
from reports.pdf_generator import generate_daily_brief_pdf


class SourceInput:
    """In-memory representation of a single feed before validation."""

    def __init__(
        self,
        df: Optional[pd.DataFrame] = None,
        file_name: Optional[str] = None,
        source_timestamp: Optional[str] = None,
        upload_date: Optional[str] = None,
        is_empty_file: bool = False,
        processing_error: Optional[str] = None,
    ) -> None:
        self.df = df
        self.file_name = file_name
        self.source_timestamp = source_timestamp
        self.upload_date = upload_date
        self.is_empty_file = is_empty_file
        self.processing_error = processing_error


def retrieve_sources_from_config_or_demo(settings: AppSettings) -> Dict[str, SourceInput]:
    """Retrieve the 4 sources from configured Google Sheets or demo CSV directory."""
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    sources: Dict[str, SourceInput] = {}

    sheet_urls = {
        "sales": (settings.gsheet_sales_url, settings.gsheet_sales_worksheet),
        "inventory": (settings.gsheet_inventory_url, settings.gsheet_inventory_worksheet),
        "staffing": (settings.gsheet_staffing_url, settings.gsheet_staffing_worksheet),
        "feedback": (settings.gsheet_feedback_url, settings.gsheet_feedback_worksheet),
    }
    demo_files = {
        "sales": DEMO_DATA_DIR / "sales.csv",
        "inventory": DEMO_DATA_DIR / "inventory.csv",
        "staffing": DEMO_DATA_DIR / "staffing.csv",
        "feedback": DEMO_DATA_DIR / "feedback.csv",
    }

    if not any(p.exists() for p in demo_files.values()):
        generate_demo_datasets()

    for name in ["sales", "inventory", "staffing", "feedback"]:
        url, ws_name = sheet_urls[name]
        url = url.strip()
        if url and settings.google_service_account_json.strip():
            df, err = load_from_google_sheet(url, settings.google_service_account_json, ws_name)
            if err:
                sources[name] = SourceInput(
                    df=None,
                    file_name=f"gsheet:{name}",
                    source_timestamp=now_str,
                    upload_date=now_str,
                    processing_error=err,
                )
            else:
                sources[name] = SourceInput(
                    df=df,
                    file_name=f"gsheet:{name}",
                    source_timestamp=now_str,
                    upload_date=now_str,
                )
        else:
            path = demo_files[name]
            df, is_empty, err = load_csv_from_path(path)
            ts = (
                datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
                if path.exists()
                else None
            )
            sources[name] = SourceInput(
                df=df,
                file_name=path.name if path.exists() else None,
                source_timestamp=ts,
                upload_date=ts,
                is_empty_file=is_empty,
                processing_error=err,
            )
    return sources


def execute_daily_workflow(
    sources_input: Optional[Dict[str, SourceInput]] = None,
    reporting_date: Optional[str] = None,
    period_start_date: Optional[str] = None,
    trigger_type: str = "manual",
    settings: Optional[AppSettings] = None,
    api_key_override: Optional[str] = None,
    expected_shift_minimums: Optional[Dict[str, int]] = None,
    enable_ai_feedback_classification: bool = False,
    prevent_duplicate_scheduled: bool = True,
) -> Tuple[
    WorkflowExecutionLog,
    Optional[AnalyticsBundle],
    Optional[StructuredAIBrief],
    Dict[str, ValidationResult],
    Optional[str],
]:
    """Run the end-to-end 15-step operational intelligence workflow."""
    cfg = settings or load_settings()
    rep_date = reporting_date or date.today().isoformat()
    run_id = f"RUN-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:5].upper()}"
    started_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Prevent duplicate scheduled runs for the same reporting date
    if trigger_type == "scheduled" and prevent_duplicate_scheduled:
        recent_runs = list_workflow_executions(limit=10)
        for r in recent_runs:
            if (
                r.get("trigger_type") == "scheduled"
                and r.get("reporting_date") == rep_date
                and r.get("status") in {"SUCCESS", "PARTIAL"}
            ):
                skip_log = WorkflowExecutionLog(
                    run_id=run_id,
                    started_at=started_at,
                    finished_at=started_at,
                    trigger_type=trigger_type,
                    reporting_date=rep_date,
                    status="SKIPPED_DUPLICATE",
                    steps_completed=["01 — Scheduled trigger skipped (already executed for reporting date)"],
                    warnings=[f"Duplicate scheduled run prevented; existing run {r.get('run_id')} already completed for {rep_date}."],
                    report_id=r.get("report_id"),
                )
                save_workflow_execution(skip_log.model_dump())
                return skip_log, None, None, {}, r.get("report_id")

    log = WorkflowExecutionLog(
        run_id=run_id,
        started_at=started_at,
        trigger_type=trigger_type,
        reporting_date=rep_date,
        status="PARTIAL",
        steps_completed=[f"01 — Triggered ({trigger_type})"],
    )

    try:
        # 02 — Retrieve sources
        raw_sources = sources_input if sources_input is not None else retrieve_sources_from_config_or_demo(cfg)
        log.steps_completed.append("02 — Retrieved authorized source reports")

        # 03..06 — Validate schemas, normalize, detect duplicates, quarantine invalid records
        validations: Dict[str, ValidationResult] = {}
        validations["sales"] = validate_sales(
            df=(raw_sources.get("sales") or SourceInput()).df,
            file_name=(raw_sources.get("sales") or SourceInput()).file_name,
            source_timestamp=(raw_sources.get("sales") or SourceInput()).source_timestamp,
            reporting_date=rep_date,
            upload_date=(raw_sources.get("sales") or SourceInput()).upload_date,
            stale_threshold_hours=cfg.stale_threshold_hours,
            processing_failed_error=(raw_sources.get("sales") or SourceInput()).processing_error,
            is_empty_file=(raw_sources.get("sales") or SourceInput()).is_empty_file,
            strict_total_check=cfg.strict_total_validation,
        )
        for sname, vfn in [
            ("inventory", validate_inventory),
            ("staffing", validate_staffing),
            ("feedback", validate_feedback),
        ]:
            src = raw_sources.get(sname) or SourceInput()
            validations[sname] = vfn(
                df=src.df,
                file_name=src.file_name,
                source_timestamp=src.source_timestamp,
                reporting_date=rep_date,
                upload_date=src.upload_date,
                stale_threshold_hours=cfg.stale_threshold_hours,
                processing_failed_error=src.processing_error,
                is_empty_file=src.is_empty_file,
            )

        log.steps_completed.extend([
            "03 — Validated all four source schemas & timestamps",
            "04 — Normalized dates, types, and status labels",
            "05 — Detected duplicate identifiers",
            "06 — Quarantined invalid records without silent deletion",
        ])

        # Optional Gemini feedback classification
        api_key = get_gemini_api_key(api_key_override)
        ai_fb_map = None
        if enable_ai_feedback_classification and not cfg.offline_demo_mode and api_key:
            fb_res = validations["feedback"]
            if fb_res.metadata.is_usable_for_kpi and not fb_res.accepted_df.empty:
                day_fb = fb_res.accepted_df[fb_res.accepted_df["feedback_date_parsed"] == rep_date]
                ai_fb_map = classify_feedback_with_gemini(
                    day_fb,
                    api_key=api_key,
                    model_name=cfg.gemini_model,
                    offline_demo_mode=cfg.offline_demo_mode,
                    timeout_seconds=cfg.gemini_timeout_seconds,
                )

        # 07..09 — Calculate KPIs, compare periods, detect anomalies
        prev_snapshot = get_latest_valid_kpi_before(rep_date)
        bundle = build_analytics_bundle(
            validations=validations,
            reporting_date=rep_date,
            currency=cfg.currency,
            period_start_date=period_start_date,
            previous_snapshot=prev_snapshot,
            expected_shift_minimums=expected_shift_minimums,
            ai_feedback_classifications=ai_fb_map,
        )
        log.warnings.extend(bundle.data_quality_warnings)
        log.steps_completed.extend([
            f"07 — Calculated KPIs programmatically ({cfg.currency})",
            "08 — Compared against previous valid reporting period",
            "09 — Detected operational anomalies & quality score",
        ])

        # 10..12 — Generate business insights, executive narrative, validate AI output
        brief = generate_daily_brief(
            bundle=bundle,
            api_key=api_key,
            model_name=cfg.gemini_model,
            offline_demo_mode=cfg.offline_demo_mode,
            timeout_seconds=cfg.gemini_timeout_seconds,
        )
        log.steps_completed.extend([
            "10 — Generated structured business insights",
            f"11 — Generated executive narrative ({brief.mode})",
            "12 — Validated AI response against Python metrics",
        ])

        # 13 — Generate PDF & HTML reports
        html_path = save_daily_brief_html(bundle, brief)
        pdf_path = generate_daily_brief_pdf(bundle, brief)
        log.steps_completed.append("13 — Generated editorial PDF & HTML reports")

        # 14 — Persist snapshot, rejected records, report & logs
        rejected_rows: Dict[str, List[Dict[str, Any]]] = {}
        for sname, vres in validations.items():
            if not vres.rejected_df.empty:
                rejected_rows[sname] = vres.rejected_df.to_dict(orient="records")

        snapshot_id = save_kpi_snapshot(bundle.model_dump(), rejected_rows_by_source=rejected_rows)
        report_id = save_daily_report(
            snapshot_id=snapshot_id,
            reporting_date=bundle.reporting_date,
            generated_at=bundle.generated_at,
            ai_mode=brief.mode,
            model_used=brief.model_used,
            is_synthetic_demo=bundle.is_synthetic_demo,
            analytics_dict=bundle.model_dump(),
            ai_brief_dict=brief.model_dump(),
            pdf_path=str(pdf_path),
            html_path=str(html_path),
            workflow_run_id=run_id,
            initial_status="PENDING_APPROVAL",
        )
        log.report_id = report_id
        log.status = "SUCCESS" if not bundle.missing_feeds else "PARTIAL"
        log.finished_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log.steps_completed.extend([
            "14 — Persisted snapshot, rejected rows & report in SQLite",
            "15 — Staged report as PENDING_APPROVAL for manager review & delivery",
        ])
        save_workflow_execution(log.model_dump())
        record_audit_event(
            event_type="WORKFLOW_COMPLETED",
            component="scheduler",
            status=log.status,
            message=f"Daily workflow {run_id} finished ({log.status}). Report ID: {report_id}",
            details={"run_id": run_id, "report_id": report_id, "currency": cfg.currency, "missing_feeds": bundle.missing_feeds},
        )
        return log, bundle, brief, validations, report_id

    except Exception as exc:
        log.status = "FAILED"
        log.error_message = str(exc)
        log.finished_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        save_workflow_execution(log.model_dump())
        record_audit_event(
            event_type="WORKFLOW_FAILED",
            component="scheduler",
            status="ERROR",
            message=f"Daily workflow {run_id} failed: {exc}",
            details={"run_id": report_id if "report_id" in locals() else run_id},
        )
        return log, None, None, {}, None


class RetailPulseSchedulerManager:
    """Manages the APScheduler BackgroundScheduler instance."""

    def __init__(self) -> None:
        self._scheduler = BackgroundScheduler()
        self._job_id = "retailpulse_daily_brief"
        self._started = False

    def ensure_started(self) -> None:
        if not self._started:
            self._scheduler.start()
            self._started = True

    def configure_schedule(self, enabled: bool, hour: int = 21, minute: int = 0) -> None:
        self.ensure_started()
        existing = self._scheduler.get_job(self._job_id)
        if existing:
            self._scheduler.remove_job(self._job_id)

        if enabled:
            self._scheduler.add_job(
                func=self._scheduled_job_callback,
                trigger=CronTrigger(hour=hour, minute=minute),
                id=self._job_id,
                replace_existing=True,
                max_instances=1,
                coalesce=True,
            )

    @staticmethod
    def _scheduled_job_callback() -> None:
        cfg = load_settings()
        log, _b, _br, _v, _rid = execute_daily_workflow(trigger_type="scheduled", settings=cfg)
        if log.status == "FAILED":
            # One controlled retry on transient scheduled failure
            execute_daily_workflow(
                trigger_type="scheduled",
                settings=cfg,
                prevent_duplicate_scheduled=False,
            )

    def get_status(self) -> Dict[str, Any]:
        if not self._started:
            return {"running": False, "job_scheduled": False, "next_run_time": None}
        job = self._scheduler.get_job(self._job_id)
        return {
            "running": self._scheduler.running,
            "job_scheduled": job is not None,
            "next_run_time": (
                job.next_run_time.strftime("%Y-%m-%d %H:%M:%S")
                if job and job.next_run_time
                else None
            ),
        }

    def shutdown(self) -> None:
        if self._started:
            self._scheduler.shutdown(wait=False)
            self._started = False


_GLOBAL_SCHEDULER: Optional[RetailPulseSchedulerManager] = None


def get_scheduler_manager() -> RetailPulseSchedulerManager:
    """Return process-wide scheduler manager singleton."""
    global _GLOBAL_SCHEDULER
    if _GLOBAL_SCHEDULER is None:
        _GLOBAL_SCHEDULER = RetailPulseSchedulerManager()
        cfg = load_settings()
        if cfg.scheduler_enabled:
            _GLOBAL_SCHEDULER.configure_schedule(
                enabled=True,
                hour=cfg.scheduler_hour,
                minute=cfg.scheduler_minute,
            )
    return _GLOBAL_SCHEDULER
