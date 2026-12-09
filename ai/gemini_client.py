"""Official Google Gen AI SDK client wrapper for RETAILPULSE AI.

Uses `google-genai` with configurable model name, request timeouts, exponential
backoff retries, rate-limit handling, and connectivity testing. Never hardcodes
or exposes API keys.
"""

from __future__ import annotations

import time
from typing import Optional, Tuple, Type

from google import genai
from google.genai import types
from pydantic import BaseModel

from core.security import redact_secrets


class GeminiClientError(Exception):
    """Raised when a Gemini API request fails after retries."""


class _PingSchema(BaseModel):
    status: str


class GeminiClient:
    """Thin, testable wrapper around `google.genai.Client`."""

    def __init__(
        self,
        api_key: str,
        model_name: str = "gemini-2.5-flash",
        timeout_seconds: int = 30,
        max_retries: int = 2,
        base_retry_delay_seconds: float = 1.5,
    ) -> None:
        if not api_key or not api_key.strip():
            raise GeminiClientError("Gemini API key is not configured.")
        self.model_name = model_name
        self.timeout_seconds = max(5, int(timeout_seconds))
        self.max_retries = max_retries
        self.base_retry_delay_seconds = base_retry_delay_seconds
        self._client = genai.Client(
            api_key=api_key.strip(),
            http_options=types.HttpOptions(timeout=self.timeout_seconds * 1000),
        )

    @staticmethod
    def _is_rate_limit_error(exc: Exception) -> bool:
        msg = str(exc).lower()
        return any(tok in msg for tok in ("429", "rate limit", "resource_exhausted", "quota"))

    def test_connectivity(self) -> Tuple[bool, int, str]:
        """Verify model availability and API key connectivity without leaking secrets."""
        start = time.monotonic()
        try:
            resp = self._client.models.generate_content(
                model=self.model_name,
                contents='Respond with {"status": "connected"}',
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=_PingSchema,
                    temperature=0.0,
                ),
            )
            elapsed_ms = int((time.monotonic() - start) * 1000)
            if getattr(resp, "text", None):
                return True, elapsed_ms, f"Connected to {self.model_name} ({elapsed_ms} ms)."
            return False, elapsed_ms, f"Model {self.model_name} returned an empty response."
        except Exception as exc:
            elapsed_ms = int((time.monotonic() - start) * 1000)
            if self._is_rate_limit_error(exc):
                return False, elapsed_ms, f"Rate limit or quota reached for {self.model_name}."
            return False, elapsed_ms, redact_secrets(f"Connectivity check failed: {type(exc).__name__}: {exc}")

    def generate_structured_json(
        self,
        system_prompt: str,
        user_payload_json: str,
        response_schema: Type[BaseModel],
        temperature: float = 0.15,
    ) -> str:
        """Call Gemini and return raw JSON text conforming to `response_schema`."""
        last_error: Optional[Exception] = None
        for attempt in range(1, self.max_retries + 2):
            try:
                response = self._client.models.generate_content(
                    model=self.model_name,
                    contents=user_payload_json,
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        response_mime_type="application/json",
                        response_schema=response_schema,
                        temperature=temperature,
                    ),
                )
                text = getattr(response, "text", None)
                if not text or not text.strip():
                    raise GeminiClientError("Gemini returned an empty response body.")
                return text.strip()
            except Exception as exc:
                last_error = exc
                if attempt <= self.max_retries:
                    backoff = self.base_retry_delay_seconds * (2 ** (attempt - 1))
                    if self._is_rate_limit_error(exc):
                        backoff = max(backoff, 3.0 * attempt)
                    time.sleep(backoff)
                    continue
                break
        if last_error and self._is_rate_limit_error(last_error):
            raise GeminiClientError(
                redact_secrets(
                    f"Gemini rate limit/quota exceeded after {self.max_retries + 1} attempt(s): {last_error}"
                )
            )
        raise GeminiClientError(
            redact_secrets(
                f"Gemini request failed after {self.max_retries + 1} attempt(s): {last_error}"
            )
        )
