"""Configurable SMTP / Gmail delivery module for RETAILPULSE AI.

Enforces manager approval, explicit recipient validation, duplicate delivery
prevention, connection testing, and explicit status states:
NOT_CONFIGURED | CONFIGURATION_INVALID | READY_TO_SEND | SENDING | DELIVERED | FAILED
"""

from __future__ import annotations

import re
import smtplib
from email.message import EmailMessage
from pathlib import Path
from typing import Optional, Tuple

from core.audit import record_audit_event
from core.database import (
    get_daily_report,
    log_email_delivery_attempt,
    mark_report_emailed,
)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def get_email_configuration_status(
    smtp_host: str,
    smtp_port: int,
    smtp_username: str,
    smtp_password: str,
    recipient_email: str = "",
) -> Tuple[str, str]:
    """Return (status_code, human_message) for SMTP configuration."""
    if not smtp_host.strip() and not smtp_username.strip() and not smtp_password.strip():
        return "NOT_CONFIGURED", "SMTP host, username, and password are not configured."
    if not smtp_host.strip() or not smtp_username.strip() or not smtp_password.strip():
        return "CONFIGURATION_INVALID", "Incomplete SMTP credentials (host, username, and password required)."
    if int(smtp_port) <= 0 or int(smtp_port) > 65535:
        return "CONFIGURATION_INVALID", f"Invalid SMTP port: {smtp_port}."
    if recipient_email and not EMAIL_RE.match(recipient_email.strip()):
        return "CONFIGURATION_INVALID", f"Invalid recipient email address: '{recipient_email}'."
    return "READY_TO_SEND", "SMTP settings valid and ready to send."


def test_smtp_connection(
    smtp_host: str,
    smtp_port: int,
    smtp_username: str,
    smtp_password: str,
    use_tls: bool = True,
) -> Tuple[bool, str]:
    """Test SMTP server reachability, STARTTLS, and authentication without sending mail."""
    status, msg = get_email_configuration_status(smtp_host, smtp_port, smtp_username, smtp_password)
    if status != "READY_TO_SEND":
        return False, msg

    try:
        with smtplib.SMTP(smtp_host.strip(), int(smtp_port), timeout=15) as server:
            server.ehlo()
            if use_tls:
                server.starttls()
                server.ehlo()
            server.login(smtp_username.strip(), smtp_password)
        return True, f"SMTP authenticated cleanly against {smtp_host}:{smtp_port}."
    except Exception as exc:
        return False, f"SMTP connection test failed: {type(exc).__name__}: {exc}"


def send_approved_report_email(
    report_id: str,
    recipient_email: str,
    smtp_host: str,
    smtp_port: int,
    smtp_username: str,
    smtp_password: str,
    use_tls: bool = True,
    attach_html: bool = True,
    allow_duplicate_resend: bool = False,
) -> Tuple[bool, str]:
    """Send an approved daily brief via SMTP. Returns (success, status_message)."""
    recip = (recipient_email or "").strip()
    if not recip or not EMAIL_RE.match(recip):
        return False, "A valid recipient email address must be explicitly configured before sending."

    cfg_status, cfg_msg = get_email_configuration_status(
        smtp_host, smtp_port, smtp_username, smtp_password, recip
    )
    if cfg_status != "READY_TO_SEND":
        return False, cfg_msg

    report = get_daily_report(report_id)
    if not report:
        return False, f"Report '{report_id}' was not found in SQLite history."

    approval_status = report.get("approval_status")
    if approval_status not in {"APPROVED", "DELIVERED"}:
        detail = (
            f"Report '{report_id}' has status '{approval_status}'. "
            "Manager approval is strictly required before email delivery."
        )
        log_email_delivery_attempt(report_id, recip, "BLOCKED", detail)
        return False, detail

    if report.get("email_sent_at") and not allow_duplicate_resend:
        detail = (
            f"Duplicate delivery prevented: Report '{report_id}' was already delivered to "
            f"{report.get('recipient_email')} at {report.get('email_sent_at')}."
        )
        log_email_delivery_attempt(report_id, recip, "BLOCKED", detail)
        return False, detail

    msg = EmailMessage()
    msg["Subject"] = f"RETAILPULSE Daily Intelligence Brief — {report['reporting_date']} ({report.get('currency', 'INR')})"
    msg["From"] = smtp_username.strip()
    msg["To"] = recip

    ai_brief = report.get("ai_brief", {})
    body_text = (
        f"RETAILPULSE // OPERATIONS INTELLIGENCE\n"
        f"Report ID: {report_id}\n"
        f"Reporting Date: {report['reporting_date']}\n"
        f"Currency: {report.get('currency', 'INR')}\n"
        f"Approved By: {report.get('approved_by') or 'Manager'} at {report.get('approved_at')}\n"
        f"AI Mode: {report.get('ai_mode')} ({report.get('model_used')})\n\n"
        f"EXECUTIVE SUMMARY\n{ai_brief.get('executive_summary', '')}\n\n"
        f"DATA RELIABILITY STATEMENT\n{ai_brief.get('data_reliability_statement') or ai_brief.get('data_quality', '')}\n"
    )
    msg.set_content(body_text)

    html_path = report.get("html_path")
    if html_path and Path(html_path).exists():
        html_bytes = Path(html_path).read_bytes()
        msg.add_alternative(html_bytes.decode("utf-8"), subtype="html")
        if attach_html:
            msg.add_attachment(
                html_bytes,
                maintype="text",
                subtype="html",
                filename=Path(html_path).name,
            )

    pdf_path = report.get("pdf_path")
    if pdf_path and Path(pdf_path).exists():
        msg.add_attachment(
            Path(pdf_path).read_bytes(),
            maintype="application",
            subtype="pdf",
            filename=Path(pdf_path).name,
        )

    try:
        with smtplib.SMTP(smtp_host.strip(), int(smtp_port), timeout=20) as server:
            server.ehlo()
            if use_tls:
                server.starttls()
                server.ehlo()
            server.login(smtp_username.strip(), smtp_password)
            server.send_message(msg)

        mark_report_emailed(report_id, recip)
        log_email_delivery_attempt(report_id, recip, "DELIVERED", f"Sent via {smtp_host}:{smtp_port}")
        record_audit_event(
            event_type="REPORT_EMAILED",
            component="emailer",
            status="SUCCESS",
            message=f"Sent approved report {report_id} to {recip}.",
            details={"report_id": report_id, "recipient": recip},
        )
        return True, f"DELIVERED: Report {report_id} successfully sent to {recip}."
    except Exception as exc:
        err = f"FAILED: SMTP delivery failed ({type(exc).__name__}: {exc})"
        log_email_delivery_attempt(report_id, recip, "FAILED", err)
        record_audit_event(
            event_type="REPORT_EMAIL_FAILED",
            component="emailer",
            status="ERROR",
            message=err,
            details={"report_id": report_id, "recipient": recip},
        )
        return False, err
