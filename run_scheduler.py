"""Standalone deployment-ready APScheduler worker for RETAILPULSE AI.

Run this script independently of the Streamlit UI (`python run_scheduler.py`)
as a worker process or cron-managed service so daily scheduled jobs execute
reliably without relying on an open browser tab.
"""

from __future__ import annotations

import signal
import sys
from typing import List, Tuple
from zoneinfo import ZoneInfo

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from config.settings import AppSettings, load_settings, validate_production_startup
from core.scheduler import execute_daily_workflow


def validate_worker_startup(settings: AppSettings | None = None) -> Tuple[bool, AppSettings, List[str]]:
    """Fail-closed worker validation before starting APScheduler."""
    cfg = settings or load_settings()
    ok, issues = validate_production_startup(cfg)
    return ok, cfg, issues


def main() -> None:
    ok, cfg, issues = validate_worker_startup()
    if not ok:
        for issue in issues:
            print(f"[RETAILPULSE WORKER] STARTUP BLOCKED: {issue}", file=sys.stderr)
        sys.exit(1)

    hour = cfg.scheduler_hour
    minute = cfg.scheduler_minute
    try:
        tz = ZoneInfo(cfg.scheduler_timezone)
    except Exception:
        tz = ZoneInfo("UTC")

    scheduler = BlockingScheduler(timezone=tz)

    def run_job() -> None:
        latest_cfg = load_settings()
        print(
            f"[RETAILPULSE WORKER] Executing scheduled daily workflow "
            f"(time={latest_cfg.scheduler_hour:02d}:{latest_cfg.scheduler_minute:02d} {latest_cfg.scheduler_timezone})"
        )
        log, _b, _br, _v, report_id = execute_daily_workflow(
            trigger_type="scheduled",
            settings=latest_cfg,
        )
        print(f"[RETAILPULSE WORKER] Finished run {log.run_id} | status={log.status} | report_id={report_id}")

    scheduler.add_job(
        run_job,
        CronTrigger(hour=hour, minute=minute, timezone=tz),
        id="retailpulse_daemon_daily",
        max_instances=1,
        coalesce=True,
    )

    def handle_sig(signum, frame):
        print("\n[RETAILPULSE WORKER] Shutting down cleanly.")
        scheduler.shutdown(wait=False)
        sys.exit(0)

    signal.signal(signal.SIGINT, handle_sig)
    signal.signal(signal.SIGTERM, handle_sig)

    print(
        f"[RETAILPULSE WORKER] Active. Daily brief scheduled at "
        f"{hour:02d}:{minute:02d} ({tz}). Press Ctrl+C to exit."
    )
    scheduler.start()


if __name__ == "__main__":
    main()
