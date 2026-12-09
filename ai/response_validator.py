"""Validation layer for Gemini AI structured outputs.

Validates JSON structure via Pydantic and enforces data-grounding invariants
(missing feeds disclosed, synthetic demonstration flag acknowledged, currency
respect, non-empty sections).
"""

from __future__ import annotations

import json
from typing import Dict, List, Optional, Tuple

from pydantic import BaseModel, Field, ValidationError

from core.models import (
    AnalyticsBundle,
    OperationalRiskItem,
    PriorityActionItem,
    StructuredAIBrief,
    StructuredInsight,
)


class GeminiSourceTimestamps(BaseModel):
    """Fixed-property timestamp object compatible with Gemini Developer API structured output."""

    sales: Optional[str] = None
    inventory: Optional[str] = None
    staffing: Optional[str] = None
    feedback: Optional[str] = None


class GeminiRiskDeveloperItem(BaseModel):
    severity: str
    domain: str
    risk: str
    evidence: str


class GeminiInsightDeveloperItem(BaseModel):
    finding: str
    supporting_evidence: str
    business_impact: str
    recommended_action: str
    priority: int
    confidence: str


class GeminiActionDeveloperItem(BaseModel):
    priority: int
    domain: str
    issue: str
    action: str
    evidence: str
    expected_impact: str
    limitation: str


class GeminiBriefDeveloperSchema(BaseModel):
    """Structured output schema tailored for the Gemini Developer API."""

    executive_summary: str
    sales_performance: str
    inventory_alerts: str
    workforce_overview: str
    customer_feedback: str
    operational_risks: List[GeminiRiskDeveloperItem]
    insights: List[GeminiInsightDeveloperItem]
    key_changes: List[str]
    priority_actions: List[GeminiActionDeveloperItem]
    data_quality: str
    data_reliability_statement: str
    missing_feeds: List[str]
    source_timestamps: GeminiSourceTimestamps


class GeminiBriefPayload(BaseModel):
    """Application-side strict validation schema for Gemini brief JSON responses."""

    executive_summary: str = Field(..., min_length=15)
    sales_performance: str = Field(..., min_length=10)
    inventory_alerts: str = Field(..., min_length=10)
    workforce_overview: str = Field(..., min_length=10)
    customer_feedback: str = Field(..., min_length=10)
    operational_risks: List[OperationalRiskItem] = Field(default_factory=list)
    insights: List[StructuredInsight] = Field(default_factory=list)
    key_changes: List[str] = Field(default_factory=list)
    priority_actions: List[PriorityActionItem] = Field(default_factory=list)
    data_quality: str = Field(..., min_length=10)
    data_reliability_statement: str = Field(default="")
    missing_feeds: List[str] = Field(default_factory=list)
    source_timestamps: Dict[str, Optional[str]] = Field(default_factory=dict)


def validate_ai_json_response(
    raw_json_text: str,
    bundle: AnalyticsBundle,
    model_used: str,
    mode: str = "gemini_live",
) -> Tuple[Optional[StructuredAIBrief], List[str]]:
    """Parse and validate raw JSON string against GeminiBriefPayload & bundle invariants."""
    errors: List[str] = []
    cleaned = raw_json_text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].strip()

    try:
        parsed_dict = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        return None, [f"Invalid JSON returned by AI model: {exc}"]

    try:
        payload = GeminiBriefPayload(**parsed_dict)
    except ValidationError as exc:
        return None, [f"Schema validation error: {exc.errors()}"]

    # Grounding check 1: Missing feeds must not be concealed
    if bundle.missing_feeds:
        combined_dq = (
            payload.data_quality
            + " "
            + payload.data_reliability_statement
            + " "
            + " ".join(payload.missing_feeds)
        ).lower()
        for mf in bundle.missing_feeds:
            domain_token = mf.split("(")[0].strip().lower()
            if domain_token not in combined_dq:
                errors.append(f"AI output omitted missing feed acknowledgment for '{mf}'.")

    # Grounding check 2: Synthetic data warning
    if bundle.is_synthetic_demo:
        combined_text = (
            payload.executive_summary + " " + payload.data_quality + " " + payload.data_reliability_statement
        ).lower()
        if not any(tok in combined_text for tok in ("synthetic", "demonstration", "demo")):
            errors.append(
                "AI output did not disclose that the underlying figures are synthetic demonstration data."
            )

    # Grounding check 3: If sales feed is missing/unavailable, AI must not invent specific sales revenue
    if not bundle.sales.available:
        sales_lower = payload.sales_performance.lower()
        if not any(tok in sales_lower for tok in ("unavailable", "missing", "cannot be", "not available", "no sales")):
            errors.append(
                "Sales feed is unavailable, but AI sales_performance did not explicitly state unavailability."
            )

    if errors:
        return None, errors

    brief = StructuredAIBrief(
        mode=mode,
        model_used=model_used,
        currency=bundle.currency,
        generated_at=bundle.generated_at,
        is_synthetic_demo=bundle.is_synthetic_demo,
        executive_summary=payload.executive_summary,
        sales_performance=payload.sales_performance,
        inventory_alerts=payload.inventory_alerts,
        workforce_overview=payload.workforce_overview,
        customer_feedback=payload.customer_feedback,
        operational_risks=payload.operational_risks,
        insights=payload.insights,
        key_changes=payload.key_changes,
        priority_actions=payload.priority_actions,
        data_quality=payload.data_quality,
        data_reliability_statement=payload.data_reliability_statement or payload.data_quality,
        missing_feeds=payload.missing_feeds or bundle.missing_feeds,
        source_timestamps=payload.source_timestamps
        or {k: v.source_timestamp for k, v in bundle.sources.items()},
        validation_passed=True,
        validation_errors=[],
    )
    return brief, []
