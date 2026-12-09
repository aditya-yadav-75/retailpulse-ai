"""Security utilities for RETAILPULSE AI.

Provides strict HTML/XML escaping, untrusted text sanitization, upload
validation, and secret redaction to prevent XSS, HTML attribute injection,
path traversal, and credential leakage.
"""

from __future__ import annotations

import html
import re
from pathlib import Path
from typing import Optional, Tuple
from xml.sax.saxutils import escape as xml_escape

ALLOWED_UPLOAD_EXTENSIONS = {".csv", ".xlsx", ".xls"}
CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
SECRET_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
    re.compile(r"(?i)(api[_-]?key|password|secret|token)\s*[:=]\s*['\"]?([^\s'\"]{6,})"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
]


def sanitize_text(value: object, max_length: int = 10000) -> str:
    """Strip unsafe control characters and bound length on untrusted strings."""
    if value is None:
        return ""
    cleaned = CONTROL_CHARS_RE.sub("", str(value))
    return cleaned[:max_length]


def escape_html(value: object) -> str:
    """Escape untrusted text for safe interpolation into HTML content and attributes."""
    return html.escape(sanitize_text(value), quote=True)


def escape_xml_for_pdf(value: object) -> str:
    """Escape untrusted text for safe rendering inside ReportLab Paragraph XML."""
    return xml_escape(sanitize_text(value), entities={'"': "&quot;", "'": "&apos;"})


def validate_upload_file(
    file_bytes: bytes,
    file_name: str,
    max_mb: int = 25,
) -> Tuple[bool, Optional[str]]:
    """Validate uploaded filename, extension, and size before parsing."""
    if not file_name or not file_name.strip():
        return False, "Uploaded file name is missing."

    safe_name = Path(file_name).name
    if safe_name != file_name and (".." in file_name or "/" in file_name or "\\" in file_name):
        return False, "Invalid upload file path."

    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_UPLOAD_EXTENSIONS:
        return False, f"Unsupported file extension '{ext}'. Allowed: {', '.join(sorted(ALLOWED_UPLOAD_EXTENSIONS))}."

    max_bytes = max(1, int(max_mb)) * 1024 * 1024
    if len(file_bytes) > max_bytes:
        return False, f"File exceeds maximum allowed upload size of {max_mb} MB."

    return True, None


def redact_secrets(text: str) -> str:
    """Scrub potential API keys, tokens, or passwords from error/log messages."""
    redacted = str(text)
    for pat in SECRET_PATTERNS:
        redacted = pat.sub("[REDACTED]", redacted)
    return redacted
