"""Official Google Gen AI SDK client wrapper for RETAILPULSE AI.

Uses `google-genai` in Gemini Developer API mode (`GEMINI_API_KEY` from AI Studio,
never Vertex AI / Enterprise Agent Platform), strips unsupported JSON Schema
properties (`additionalProperties`), distinguishes transient vs. deterministic
errors, retries only transient failures with bounded exponential backoff, and
redacts all API keys from errors/logs.
"""

from __future__ import annotations

import copy
import time
from typing import Any, Dict, Optional, Tuple, Type, Union

from google import genai
from google.genai import _transformers as genai_transformers
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel

from core.security import redact_secrets


class GeminiClientError(Exception):
    """Raised when a Gemini Developer API request fails."""

    def __init__(
        self,
        message: str,
        error_type: str = "api_error",
        status_code: Optional[int] = None,
    ) -> None:
        super().__init__(message)
        self.error_type = error_type
        self.status_code = status_code


class _PingSchema(BaseModel):
    status: str


def sanitize_schema_for_developer_api(schema_dict: Dict[str, Any]) -> Dict[str, Any]:
    """Recursively remove JSON Schema keys unsupported by Gemini Developer API."""
    cleaned: Dict[str, Any] = {}
    banned_keys = {"additionalProperties", "additional_properties", "$schema"}
    for key, val in schema_dict.items():
        if key in banned_keys:
            continue
        if isinstance(val, dict):
            cleaned[key] = sanitize_schema_for_developer_api(val)
        elif isinstance(val, list):
            cleaned[key] = [
                sanitize_schema_for_developer_api(item) if isinstance(item, dict) else copy.deepcopy(item)
                for item in val
            ]
        else:
            cleaned[key] = copy.deepcopy(val)
    return cleaned


def build_developer_api_schema(
    response_schema: Union[Type[BaseModel], Dict[str, Any]],
    api_client: Optional[Any] = None,
) -> Union[types.Schema, Dict[str, Any]]:
    """Build a Gemini Developer API compatible response_schema without additionalProperties."""
    if isinstance(response_schema, dict):
        sanitized = sanitize_schema_for_developer_api(response_schema)
        if api_client is not None:
            return genai_transformers.t_schema(api_client, sanitized) or sanitized
        return sanitized

    try:
        # Strip any accidental additionalProperties from generated JSON schema if needed
        raw_json_schema = sanitize_schema_for_developer_api(response_schema.model_json_schema())
        if api_client is not None:
            converted = genai_transformers.t_schema(api_client, raw_json_schema)
            if converted is not None:
                return converted
        return raw_json_schema
    except Exception as exc:
        raise GeminiClientError(
            redact_secrets(f"Invalid Developer API response schema: {exc}"),
            error_type="invalid_request",
        ) from exc


class GeminiClient:
    """Thin, testable wrapper around `google.genai.Client` (Developer API mode)."""

    def __init__(
        self,
        api_key: str,
        model_name: str = "gemini-3.5-flash-lite",
        timeout_seconds: int = 30,
        max_retries: int = 2,
        base_retry_delay_seconds: float = 1.5,
    ) -> None:
        if not api_key or not api_key.strip():
            raise GeminiClientError("Gemini API key is not configured.", error_type="auth_error")
        self.model_name = model_name
        self.timeout_seconds = max(5, int(timeout_seconds))
        self.max_retries = max(0, int(max_retries))
        self.base_retry_delay_seconds = max(0.0, float(base_retry_delay_seconds))
        self._client = genai.Client(
            api_key=api_key.strip(),
            http_options=types.HttpOptions(timeout=self.timeout_seconds * 1000),
        )

    @staticmethod
    def classify_error(exc: Exception) -> Tuple[str, bool, Optional[int], str]:
        """Return (error_type, is_retryable, status_code, human_prefix)."""
        if isinstance(exc, GeminiClientError):
            retryable = exc.error_type in {"quota_error", "timeout", "server_error"}
            return exc.error_type, retryable, exc.status_code, exc.error_type.upper()

        code = getattr(exc, "code", None)
        if not isinstance(code, int):
            code = getattr(exc, "status_code", None)
        msg = str(exc).lower()

        if isinstance(exc, TimeoutError) or code == 504 or any(
            tok in msg for tok in ("timed out", "timeout", "deadline_exceeded", "readtimeout", "connecttimeout")
        ):
            return "timeout", True, code, "TIMEOUT"

        if code in {401, 403} or any(
            tok in msg
            for tok in (
                "api key not valid",
                "api_key_invalid",
                "invalid api key",
                "unauthenticated",
                "unauthorized",
                "permission_denied",
                "permission denied",
            )
        ):
            return "auth_error", False, code, "AUTHENTICATION FAILED"

        if code == 429 or any(
            tok in msg for tok in ("429", "rate limit", "resource_exhausted", "quota", "too many requests")
        ):
            return "quota_error", True, code or 429, "QUOTA EXCEEDED"

        if isinstance(exc, ValueError) or code in {400, 404} or any(
            tok in msg
            for tok in (
                "additionalproperties",
                "invalid_argument",
                "bad request",
                "not supported",
                "unsupported",
                "malformed",
                "not found",
            )
        ):
            return "invalid_request", False, code or 400, "INVALID REQUEST"

        if isinstance(exc, genai_errors.ClientError) and code and 400 <= code < 500:
            return "invalid_request", False, code, "INVALID REQUEST"

        if isinstance(exc, (genai_errors.ServerError, ConnectionError, OSError)) or (
            isinstance(code, int) and code >= 500
        ) or any(tok in msg for tok in ("500", "502", "503", "unavailable", "internal server error", "connection")):
            return "server_error", True, code, "SERVER ERROR"

        return "server_error", True, code, "API ERROR"

    def test_connectivity(self) -> Tuple[bool, int, str]:
        """Verify model availability and API key connectivity without leaking secrets."""
        start = time.monotonic()
        try:
            dev_schema = build_developer_api_schema(_PingSchema, getattr(self._client, "_api_client", None))
            resp = self._client.models.generate_content(
                model=self.model_name,
                contents='Respond with {"status": "connected"}',
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=dev_schema,
                    temperature=0.0,
                ),
            )
            elapsed_ms = int((time.monotonic() - start) * 1000)
            if getattr(resp, "text", None):
                return True, elapsed_ms, f"Connected to {self.model_name} ({elapsed_ms} ms)."
            return False, elapsed_ms, f"Model {self.model_name} returned an empty response."
        except Exception as exc:
            elapsed_ms = int((time.monotonic() - start) * 1000)
            err_type, _retryable, _code, prefix = self.classify_error(exc)
            if err_type == "quota_error":
                return False, elapsed_ms, f"Rate limit or quota reached for {self.model_name}."
            if err_type == "auth_error":
                return False, elapsed_ms, f"Authentication failed for {self.model_name}: verify GEMINI_API_KEY."
            return False, elapsed_ms, redact_secrets(f"{prefix}: {type(exc).__name__}: {exc}")

    def generate_structured_json(
        self,
        system_prompt: str,
        user_payload_json: str,
        response_schema: Union[Type[BaseModel], Dict[str, Any]],
        temperature: float = 0.15,
    ) -> str:
        """Call Gemini Developer API and return raw JSON text conforming to `response_schema`."""
        dev_schema = build_developer_api_schema(
            response_schema,
            getattr(self._client, "_api_client", None),
        )
        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            response_mime_type="application/json",
            response_schema=dev_schema,
            temperature=temperature,
        )

        last_error: Optional[Exception] = None
        last_classification: Tuple[str, bool, Optional[int], str] = ("api_error", False, None, "API ERROR")
        attempts_used = 0

        for attempt in range(1, self.max_retries + 2):
            attempts_used = attempt
            try:
                response = self._client.models.generate_content(
                    model=self.model_name,
                    contents=user_payload_json,
                    config=config,
                )
                text = getattr(response, "text", None)
                if not text or not text.strip():
                    raise GeminiClientError(
                        "Gemini returned an empty response body.",
                        error_type="server_error",
                    )
                return text.strip()
            except Exception as exc:
                last_error = exc
                err_type, retryable, code, prefix = self.classify_error(exc)
                last_classification = (err_type, retryable, code, prefix)
                if retryable and attempt <= self.max_retries:
                    backoff = min(self.base_retry_delay_seconds * (2 ** (attempt - 1)), 8.0)
                    if err_type == "quota_error":
                        backoff = min(max(backoff, 3.0 * attempt), 10.0)
                    time.sleep(backoff)
                    continue
                break

        err_type, _retryable, code, prefix = last_classification
        raise GeminiClientError(
            redact_secrets(
                f"{prefix} ({self.model_name}, attempt {attempts_used}/{self.max_retries + 1}): {last_error}"
            ),
            error_type=err_type,
            status_code=code,
        )
