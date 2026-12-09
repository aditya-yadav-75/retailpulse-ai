# RETAILPULSE AI — Data-Grounded Narrative Prompt Documentation (Deliverable 2)

## 1. Prompt Engineering Strategy

The RETAILPULSE AI prompt architecture solves three primary failure modes in enterprise LLM reporting:

1. **Numerical Hallucination**: Mitigated by performing 100% of arithmetic in Python (`core/analytics.py`) and explicitly prohibiting the LLM from recalculating or inventing KPIs.
2. **Unsupported Causal Claims & Missing-Data Blindness**: Mitigated by injecting explicit `source_availability`, `missing_feeds`, `validation_status`, and `previous_period_comparison` metadata into the input JSON, paired with strict rules forbidding directional claims without valid baselines.
3. **Indirect Prompt Injection via Customer Feedback**: Mitigated by isolating customer comments inside `sample_complaint_excerpts_untrusted` / `untrusted_comment_text` fields and instructing the model to treat them strictly as untrusted data.

## 2. System Prompt (`prompts/retail_analyst_system_prompt.txt`)

- Enforces 17 strict grounding rules (use only supplied validated information, never invent numbers or causes, distinguish facts vs interpretations, return `null` for unavailable metrics, never conceal data-quality warnings, disclose synthetic demonstration data).
- Requires 10 structured management sections: Executive Summary, Sales Performance, Inventory Alerts, Workforce Overview, Customer Feedback, Key Changes, Priority Actions, Data Quality, Missing Feeds, and Source Timestamps.

## 3. Structured JSON Schema & Validation (`ai/response_validator.py`)

Gemini is invoked with `response_mime_type="application/json"` and `response_schema=GeminiBriefPayload`. Every response is parsed by Pydantic and audited for:
- Required narrative sections and non-empty fields.
- Explicit acknowledgment of any `missing_feeds` present in the `AnalyticsBundle`.
- Explicit disclosure whenever `is_synthetic_demo == True`.

If validation fails, `ai/ai_analyzer.py` executes one controlled retry supplying the exact validation errors; if the retry fails or the API is unreachable, it enters a clearly labelled fallback state rather than displaying unverified AI claims.
