"""15-Step Daily Workflow Orchestrator & Deployment-Aware Scheduler for RETAILPULSE AI.

Workflow sequence:
01 — Trigger (manual or scheduled)
02 — Retrieve authorized source reports
03 — Validate schemas, timestamps, and freshness
04 — Normalize records
05 — Detect duplicates
06 — Quarantine invalid records
07 — Calculate KPIs in Python (Decimal precision)
08 — Compare reporting periods
09 — Detect operational anomalies
10 — Generate business insights
11 — Generate executive narrative (Gemini or explicit Offline Demo)
12 — Validate AI output
13 — Generate PDF & HTML reports and persist to durable storage
14 — Save snapshot, rejected rows, report, and audit logs
15 — Stage for manager approval & delivery
"""

from __future__ import annotations

import atexit
import threading
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import pandas as pd
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from ai.ai_analyzer import classify_feedback_with_gemini, generate_daily_brief
from config.settings import (
    DEMO_DATA_DIR,
    AppSettings,
    get_gemini_api_key,
    get_google_service_account_dict,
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
    update_report_paths,
)
from core.models import AnalyticsBundle, StructuredAIBrief, WorkflowExecutionLog
from core.security import redact_secrets
from core.sheets_connector import load_from_google_sheet
from core.storage import save_report_artifact
from core.validator import (
    ValidationResult,
    validate_feedback,
    validate_inventory,
    validate_sales,
    validate_staffing,
)
from reports.html_generator import render_daily_brief_html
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


def retrieve_sources_from_config_or_demo(
    settings: AppSettings,
    target_date: Optional[date] = None,
) -> Dict[str, SourceInput]:
    """Retrieve the 4 sources from configured Google Sheets or fresh demo data.

    In production mode (`is_production=True`), missing Google Sheet configs stay
    Missing rather than silently substituting synthetic demo records.
    In offline demo mode, regenerates fresh current-date demo data so scheduled
    jobs never read stale demo CSV files.
    """
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    sources: Dict[str, SourceInput] = {}

    sheet_urls = {
        "sales": (settings.gsheet_sales_url, settings.gsheet_sales_worksheet),
        "inventory": (settings.gsheet_inventory_url, settings.gsheet_inventory_worksheet),
        "staffing": (settings.gsheet_staffing_url, settings.gsheet_staffing_worksheet),
        "feedback": (settings.gsheet_feedback_url, settings.gsheet_feedback_worksheet),
    }
    has_gsheet_creds = bool(
        settings.google_service_account_json.strip() or get_google_service_account_dict()
    )

    demo_files: Optional[Dict[str, Path]] = None
    if not settings.is_production and settings.offline_demo_mode:
        # Only regenerate if any sheet isn't configured; keep production data untouched
        if not all(url.strip() and has_gsheet_creds for url, _ in sheet_urls.values()):
            demo_files = generate_demo_datasets(end_date=target_date or date.today(), output_dir=DEMO_DATA_DIR)

    for name in ["sales", "inventory", "staffing", "feedback"]:
        url, ws_name = sheet_urls[name]
        url = url.strip()
        if url and has_gsheet_creds:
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
                    file_name=f"gsheet:{name}/{ws_name}",
                    source_timestamp=now_str,
                    upload_date=now_str,
                )
        elif demo_files and name in demo_files:
            path = demo_files[name]
            df, is_empty, err = load_csv_from_path(path)
            ts = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
            sources[name] = SourceInput(
                df=df,
                file_name=path.name,
                source_timestamp=ts,
                upload_date=ts,
                is_empty_file=is_empty,
                processing_error=err,
            )
        else:
            sources[name] = SourceInput()
    return sources


_WORKFLOW_RUN_LOCK = threading.Lock()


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
    """Run the end-to-end 15-step operational intelligence workflow with overlap lock."""
    cfg = settings or load_settings()
    rep_date = reporting_date or date.today().isoformat()
    run_id = f"RUN-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:5].upper()}"
    started_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if not _WORKFLOW_RUN_LOCK.acquire(blocking=False):
        busy_log = WorkflowExecutionLog(
            run_id=run_id,
            started_at=started_at,
            finished_at=started_at,
            trigger_type=trigger_type,
            reporting_date=rep_date,
            status="SKIPPED_CONCURRENT",
            steps_completed=["01 — Skipped overlapping workflow execution"],
            warnings=["Another workflow execution is currently active."],
        )
        save_workflow_execution(busy_log.model_dump())
        return busy_log, None, None, {}, None

    try:
        # Idempotency check for scheduled runs on the same reporting date
        if trigger_type == "scheduled" and prevent_duplicate_scheduled:
            recent_runs = list_workflow_executions(limit=15)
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
                        steps_completed=["01 — Scheduled trigger skipped (idempotent: already executed today)"],
                        warnings=[f"Existing scheduled run {r.get('run_id')} already completed for {rep_date}."],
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

        # 02 — Retrieve sources
        target_dt = date.fromisoformat(rep_date)
        raw_sources = (
            sources_input
            if sources_input is not None
            else retrieve_sources_from_config_or_demo(cfg, target_date=target_dt)
        )
        log.steps_completed.append("02 — Retrieved authorized source reports")

        # 03..06 — Validate schemas, normalize, detect duplicates, quarantine invalid records
        validations: Dict[str, ValidationResult] = {}
        s_src = raw_sources.get("sales") or SourceInput()
        validations["sales"] = validate_sales(
            df=s_src.df,
            file_name=s_src.file_name,
            source_timestamp=s_src.source_timestamp,
            reporting_date=rep_date,
            upload_date=s_src.upload_date,
            stale_threshold_hours=cfg.stale_threshold_hours,
            processing_failed_error=s_src.processing_error,
            is_empty_file=s_src.is_empty_file,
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

        # 13 & 14 — Persist snapshot, report record, and durable PDF/HTML artifacts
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
            workflow_run_id=run_id,
            initial_status="PENDING_APPROVAL",
        )

        html_str = render_daily_brief_html(bundle, brief, report_id=report_id, theme="light")
        _html_uri, html_local = save_report_artifact(
            report_id=report_id,
            artifact_type="html",
            file_name=f"retailpulse_brief_{bundle.reporting_date}_{report_id}.html",
            content_bytes=html_str.encode("utf-8"),
        )
        pdf_path = generate_daily_brief_pdf(bundle, brief, report_id=report_id)
        _pdf_uri, pdf_local = save_report_artifact(
            report_id=report_id,
            artifact_type="pdf",
            file_name=f"retailpulse_brief_{bundle.reporting_date}_{report_id}.pdf",
            content_bytes=Path(pdf_path).read_bytes(),
        )
        update_report_paths(report_id, pdf_path=pdf_local or str(pdf_path), html_path=html_local)

        log.report_id = report_id
        log.status = "SUCCESS" if not bundle.missing_feeds else "PARTIAL"
        log.finished_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log.steps_completed.extend([
            "13 — Generated PDF & HTML reports and persisted artifacts",
            "14 — Saved snapshot, rejected rows & audit logs",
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
        safe_err = redact_secrets(str(exc))
        fail_log = WorkflowExecutionLog(
            run_id=run_id,
            started_at=started_at,
            finished_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            trigger_type=trigger_type,
            reporting_date=rep_date,
            status="FAILED",
            steps_completed=["01 — Workflow encountered exception"],
            error_message=safe_err,
        )
        save_workflow_execution(fail_log.model_dump())
        record_audit_event(
            event_type="WORKFLOW_FAILED",
            component="scheduler",
            status="ERROR",
            message=f"Daily workflow {run_id} failed: {safe_err}",
            details={"run_id": run_id},
        )
        return fail_log, None, None, {}, None
    finally:
        _WORKFLOW_RUN_LOCK.release()


def _resolve_timezone(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name.strip() or "Asia/Kolkata")
    except Exception:
        return ZoneInfo("UTC")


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
            atexit.register(self.shutdown)

    def configure_schedule(
        self,
        enabled: bool,
        hour: int = 21,
        minute: int = 0,
        timezone_name: str = "Asia/Kolkata",
    ) -> None:
        self.ensure_started()
        existing = self._scheduler.get_job(self._job_id)
        if existing:
            self._scheduler.remove_job(self._job_id)

        if enabled:
            tz = _resolve_timezone(timezone_name)
            self._scheduler.add_job(
                func=self._scheduled_job_callback,
                trigger=CronTrigger(hour=hour, minute=minute, timezone=tz),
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
                job.next_run_time.strftime("%Y-%m-%d %H:%M:%S %Z")
                if job and job.next_run_time
                else None
            ),
        }

    def shutdown(self) -> None:
        if self._started:
            try:
                self._scheduler.shutdown(wait=False)
            except Exception:
                pass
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
                timezone_name=cfg.scheduler_timezone,
            )
    return _GLOBAL_SCHEDULER
