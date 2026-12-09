"""Configurable SMTP / Gmail delivery module for RETAILPULSE AI.

Enforces RBAC (Admin/Manager only), manager approval, atomic delivery lock
(APPROVED -> SENDING -> DELIVERED with automatic rollback to APPROVED on SMTP
failure), explicit recipient validation, and secret redaction.
"""

from __future__ import annotations

import re
import smtplib
from email.message import EmailMessage
from typing import Tuple

from core.audit import record_audit_event
from core.database import (
    acquire_report_delivery_lock,
    get_daily_report,
    log_email_delivery_attempt,
    mark_report_emailed,
    release_report_delivery_lock_on_failure,
)
from core.security import redact_secrets
from core.storage import load_report_artifact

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
        return False, redact_secrets(f"SMTP connection test failed: {type(exc).__name__}: {exc}")


def send_approved_report_email(
    report_id: str,
    recipient_email: str,
    smtp_host: str,
    smtp_port: int,
    smtp_username: str,
    smtp_password: str,
    use_tls: bool = True,
    sender_email: str = "",
    attach_html: bool = True,
    actor_username: str = "Manager",
    actor_role: str = "Manager",
) -> Tuple[bool, str]:
    """Send an approved daily brief via SMTP with atomic concurrency & rollback."""
    recip = (recipient_email or "").strip()
    if not recip or not EMAIL_RE.match(recip):
        return False, "A valid recipient email address must be explicitly configured before sending."

    cfg_status, cfg_msg = get_email_configuration_status(
        smtp_host, smtp_port, smtp_username, smtp_password, recip
    )
    if cfg_status != "READY_TO_SEND":
        return False, cfg_msg

    # Enforce RBAC and atomic APPROVED -> SENDING lock at database layer
    try:
        acquire_report_delivery_lock(report_id, actor_username=actor_username, actor_role=actor_role)
    except (PermissionError, ValueError) as exc:
        log_email_delivery_attempt(report_id, recip, "BLOCKED", str(exc))
        return False, str(exc)

    report = get_daily_report(report_id)
    if not report:
        release_report_delivery_lock_on_failure(report_id, "Report disappeared after lock.")
        return False, f"Report '{report_id}' was not found."

    msg = EmailMessage()
    from_addr = (sender_email or "").strip() or smtp_username.strip()
    msg["Subject"] = f"RETAILPULSE Daily Intelligence Brief — {report['reporting_date']} ({report.get('currency', 'INR')})"
    msg["From"] = from_addr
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

    html_bytes = load_report_artifact(report_id, "html", local_path_hint=report.get("html_path"))
    if html_bytes:
        msg.add_alternative(html_bytes.decode("utf-8"), subtype="html")
        if attach_html:
            msg.add_attachment(
                html_bytes,
                maintype="text",
                subtype="html",
                filename=f"retailpulse_brief_{report['reporting_date']}.html",
            )

    pdf_bytes = load_report_artifact(report_id, "pdf", local_path_hint=report.get("pdf_path"))
    if pdf_bytes:
        msg.add_attachment(
            pdf_bytes,
            maintype="application",
            subtype="pdf",
            filename=f"retailpulse_brief_{report['reporting_date']}.pdf",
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
            details={"report_id": report_id, "recipient": recip, "actor": actor_username},
        )
        return True, f"DELIVERED: Report {report_id} successfully sent to {recip}."
    except Exception as exc:
        err = redact_secrets(f"FAILED: SMTP delivery failed ({type(exc).__name__}: {exc})")
        release_report_delivery_lock_on_failure(report_id, err)
        log_email_delivery_attempt(report_id, recip, "FAILED", err)
        record_audit_event(
            event_type="REPORT_EMAIL_FAILED",
            component="emailer",
            status="ERROR",
            message=err,
            details={"report_id": report_id, "recipient": recip},
        )
        return False, err
