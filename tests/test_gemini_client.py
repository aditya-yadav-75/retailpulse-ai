"""Automated tests for Gemini Developer API client, schema compatibility, retries, and fallback."""

from __future__ import annotations

import json
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest
from google.genai import errors as genai_errors

from ai.ai_analyzer import FeedbackSentimentBatch, generate_daily_brief
from ai.gemini_client import (
    GeminiClient,
    GeminiClientError,
    _PingSchema,
    build_developer_api_schema,
)
from ai.response_validator import GeminiBriefDeveloperSchema, GeminiBriefPayload
from core.analytics import build_analytics_bundle
from core.validator import (
    validate_feedback,
    validate_inventory,
    validate_sales,
    validate_staffing,
)


def _sample_bundle():
    rep_date = date.today().isoformat()
    now_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    s_df = pd.DataFrame(
        [
            {
                "transaction_id": "G-TX-1",
                "transaction_date": rep_date,
                "product_id": "P1",
                "product_name": "Smart Watch",
                "category": "Electronics",
                "quantity": 1,
                "unit_price": 4999.0,
                "discount": 0.0,
                "total_amount": 4999.0,
                "payment_method": "UPI",
                "is_synthetic_demo": True,
            }
        ]
    )
    vals = {
        "sales": validate_sales(s_df, "s.csv", now_ts, rep_date),
        "inventory": validate_inventory(None, reporting_date=rep_date),
        "staffing": validate_staffing(None, reporting_date=rep_date),
        "feedback": validate_feedback(None, reporting_date=rep_date),
    }
    return build_analytics_bundle(vals, rep_date, currency="INR")


def test_developer_api_schemas_exclude_additional_properties():
    client = GeminiClient(api_key="AIza" + "DummyTestSerializationKey12345")
    assert getattr(client._client, "vertexai", False) is False

    for schema_cls in (
        GeminiBriefDeveloperSchema,
        GeminiBriefPayload,
        FeedbackSentimentBatch,
        _PingSchema,
    ):
        schema_obj = build_developer_api_schema(schema_cls, client._client._api_client)
        dumped = schema_obj.model_dump(exclude_none=True, by_alias=True)
        serialized = json.dumps(dumped)
        assert "additionalProperties" not in serialized
        assert "additional_properties" not in serialized


def test_valid_developer_api_request_and_response_parsing():
    bundle = _sample_bundle()
    valid_json = json.dumps(
        {
            "executive_summary": "Synthetic demonstration brief: net revenue was INR 4,999.00 while inventory, staffing, and feedback feeds are missing.",
            "sales_performance": "Net revenue reached INR 4,999.00 from 1 transaction.",
            "inventory_alerts": "Inventory feed unavailable.",
            "workforce_overview": "Staffing feed unavailable.",
            "customer_feedback": "Feedback feed unavailable.",
            "operational_risks": [
                {"severity": "CRITICAL", "domain": "Data Quality", "risk": "3 feeds missing", "evidence": "inventory, staffing, feedback"}
            ],
            "insights": [
                {
                    "finding": "Single-feed visibility",
                    "supporting_evidence": "Sales present, 3 feeds missing",
                    "business_impact": "Cross-domain correlation unavailable",
                    "recommended_action": "Ingest missing feeds",
                    "priority": 1,
                    "confidence": "HIGH",
                }
            ],
            "key_changes": ["No prior valid comparison snapshot."],
            "priority_actions": [
                {
                    "priority": 1,
                    "domain": "Operations",
                    "issue": "Missing feeds",
                    "action": "Upload inventory, staffing, feedback CSVs",
                    "evidence": "3 sources missing",
                    "expected_impact": "Complete operational visibility",
                    "limitation": "Synthetic demo dataset",
                }
            ],
            "data_quality": "Synthetic demo data active. Missing feeds: inventory, staffing, feedback.",
            "data_reliability_statement": "PARTIAL reliability; inventory, staffing, feedback missing.",
            "missing_feeds": ["inventory (Missing)", "staffing (Missing)", "feedback (Missing)"],
            "source_timestamps": {"sales": bundle.sources["sales"].source_timestamp, "inventory": None, "staffing": None, "feedback": None},
        }
    )

    mock_resp = SimpleNamespace(text=valid_json)
    with patch("ai.gemini_client.genai.Client") as mock_genai:
        mock_models = mock_genai.return_value.models
        mock_models.generate_content.return_value = mock_resp
        mock_genai.return_value._api_client = None

        brief = generate_daily_brief(
            bundle,
            api_key="AIza" + "DummyKey123456789012345",
            model_name="gemini-2.5-flash",
            offline_demo_mode=False,
        )

    assert brief.mode == "gemini_live"
    assert brief.validation_passed is True
    assert "4,999.00" in brief.executive_summary
    call_kwargs = mock_models.generate_content.call_args.kwargs
    assert call_kwargs["model"] == "gemini-2.5-flash"
    assert call_kwargs["config"].response_mime_type == "application/json"
    schema_dump = json.dumps(call_kwargs["config"].response_schema)
    assert "additionalProperties" not in schema_dump


def test_invalid_ai_response_triggers_bounded_correction_then_fallback():
    bundle = _sample_bundle()
    malformed_resp = SimpleNamespace(text="{not-valid-json")

    with patch("ai.gemini_client.genai.Client") as mock_genai:
        mock_genai.return_value.models.generate_content.return_value = malformed_resp
        mock_genai.return_value._api_client = None
        brief = generate_daily_brief(
            bundle,
            api_key="AIza" + "DummyKey123456789012345",
            model_name="gemini-2.5-flash",
            offline_demo_mode=False,
        )

    assert brief.mode == "fallback_error"
    assert brief.validation_passed is False
    assert any("Invalid JSON" in err for err in brief.validation_errors)
    assert mock_genai.return_value.models.generate_content.call_count == 2


def test_authentication_failure_does_not_retry_and_redacts_key():
    fake_key = "AIza" + "FakeSecretKeyMustNotLeak999"
    auth_exc = genai_errors.ClientError(403, {"error": {"message": f"API_KEY_INVALID for key {fake_key}"}})

    with patch("ai.gemini_client.genai.Client") as mock_genai, patch("ai.gemini_client.time.sleep") as mock_sleep:
        mock_genai.return_value._api_client = None
        mock_genai.return_value.models.generate_content.side_effect = auth_exc
        client = GeminiClient(api_key=fake_key, max_retries=2, base_retry_delay_seconds=0.5)

        with pytest.raises(GeminiClientError) as exc_info:
            client.generate_structured_json("sys", "{}", GeminiBriefDeveloperSchema)

        assert exc_info.value.error_type == "auth_error"
        assert fake_key not in str(exc_info.value)
        assert "[REDACTED]" in str(exc_info.value)
        # Deterministic auth failure must NOT retry 3 times
        assert mock_genai.return_value.models.generate_content.call_count == 1
        mock_sleep.assert_not_called()

        ok, _ms, status_msg = client.test_connectivity()
        assert not ok
        assert "authentication failed" in status_msg.lower()
        assert fake_key not in status_msg


def test_invalid_request_does_not_retry():
    bad_req = ValueError("additionalProperties is only supported in Enterprise mode")
    with patch("ai.gemini_client.genai.Client") as mock_genai, patch("ai.gemini_client.time.sleep") as mock_sleep:
        mock_genai.return_value._api_client = None
        mock_genai.return_value.models.generate_content.side_effect = bad_req
        client = GeminiClient(api_key="AIza" + "DummyKey123456789012345", max_retries=2)

        with pytest.raises(GeminiClientError) as exc_info:
            client.generate_structured_json("sys", "{}", GeminiBriefDeveloperSchema)

        assert exc_info.value.error_type == "invalid_request"
        assert mock_genai.return_value.models.generate_content.call_count == 1
        mock_sleep.assert_not_called()


def test_quota_exhaustion_retries_with_bounded_backoff():
    quota_exc = genai_errors.ClientError(429, {"error": {"message": "RESOURCE_EXHAUSTED quota exceeded"}})
    with patch("ai.gemini_client.genai.Client") as mock_genai, patch("ai.gemini_client.time.sleep") as mock_sleep:
        mock_genai.return_value._api_client = None
        mock_genai.return_value.models.generate_content.side_effect = quota_exc
        client = GeminiClient(api_key="AIza" + "DummyKey123456789012345", max_retries=2, base_retry_delay_seconds=1.0)

        with pytest.raises(GeminiClientError) as exc_info:
            client.generate_structured_json("sys", "{}", GeminiBriefDeveloperSchema)

        assert exc_info.value.error_type == "quota_error"
        assert exc_info.value.status_code == 429
        assert mock_genai.return_value.models.generate_content.call_count == 3
        assert mock_sleep.call_count == 2


def test_transient_server_error_retries_and_recovers():
    server_exc = genai_errors.ServerError(503, {"error": {"message": "Service temporarily unavailable"}})
    good_resp = SimpleNamespace(text='{"status": "connected"}')

    with patch("ai.gemini_client.genai.Client") as mock_genai, patch("ai.gemini_client.time.sleep") as mock_sleep:
        mock_genai.return_value._api_client = None
        mock_genai.return_value.models.generate_content.side_effect = [server_exc, TimeoutError("timed out"), good_resp]
        client = GeminiClient(api_key="AIza" + "DummyKey123456789012345", max_retries=2, base_retry_delay_seconds=0.25)
        out = client.generate_structured_json("sys", "{}", _PingSchema)

    assert out == '{"status": "connected"}'
    assert mock_genai.return_value.models.generate_content.call_count == 3
    assert mock_sleep.call_count == 2


def test_deterministic_fallback_when_gemini_unavailable():
    bundle = _sample_bundle()

    # 1. Explicit offline demo mode
    offline = generate_daily_brief(bundle, api_key="", offline_demo_mode=True)
    assert offline.mode == "offline_demo"
    assert offline.validation_passed is True

    # 2. Live mode enabled, transient server outage -> deterministic fallback_error preserving Python KPIs
    with patch("ai.gemini_client.genai.Client") as mock_genai, patch("ai.gemini_client.time.sleep"):
        mock_genai.return_value._api_client = None
        mock_genai.return_value.models.generate_content.side_effect = ConnectionError("Upstream unreachable")
        fallback = generate_daily_brief(
            bundle,
            api_key="AIza" + "DummyKey123456789012345",
            offline_demo_mode=False,
        )

    assert fallback.mode == "fallback_error"
    assert fallback.validation_passed is False
    assert "SERVER_ERROR" in fallback.executive_summary
    assert "4,999.00" in fallback.sales_performance
