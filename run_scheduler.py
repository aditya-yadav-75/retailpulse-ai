"""Standalone APScheduler daemon process for RETAILPULSE AI.

Run this script independently of the Streamlit UI (`python run_scheduler.py`)
so daily scheduled jobs execute at 9:00 PM even when no browser tab is open.
"""

from __future__ import annotations

import signal
import sys
import time

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from config.settings import load_settings
from core.scheduler import execute_daily_workflow


def main() -> None:
    cfg = load_settings()
    hour = cfg.scheduler_hour
    minute = cfg.scheduler_minute

    scheduler = BlockingScheduler()

    def run_job() -> None:
        latest_cfg = load_settings()
        print(f"[RETAILPULSE SCHEDULER] Executing daily workflow (hour={latest_cfg.scheduler_hour}, min={latest_cfg.scheduler_minute})")
        log, _b, _br, _v, report_id = execute_daily_workflow(trigger_type="scheduled", settings=latest_cfg)
        print(f"[RETAILPULSE SCHEDULER] Finished run {log.run_id} | status={log.status} | report_id={report_id}")

    scheduler.add_job(run_job, CronTrigger(hour=hour, minute=minute), id="retailpulse_daemon_daily")

    def handle_sig(signum, frame):
        print("\n[RETAILPULSE SCHEDULER] Shutting down cleanly.")
        scheduler.shutdown(wait=False)
        sys.exit(0)

    signal.signal(signal.SIGINT, handle_sig)
    signal.signal(signal.SIGTERM, handle_sig)

    print(f"[RETAILPULSE SCHEDULER] Active. Daily brief scheduled at {hour:02d}:{minute:02d} local time. Press Ctrl+C to exit.")
    scheduler.start()


if __name__ == "__main__":
    main()
