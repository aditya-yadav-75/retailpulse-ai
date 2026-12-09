"""Core Pydantic models for RETAILPULSE AI.

Defines strict data contracts across ingestion, validation, analytics,
period comparison, Gemini AI structured output, and historical reporting.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class SourceName(str, Enum):
    SALES = "sales"
    INVENTORY = "inventory"
    STAFFING = "staffing"
    FEEDBACK = "feedback"


class SourceStatus(str, Enum):
    MISSING = "Missing"
    UPLOADED = "Uploaded"
    VALIDATED = "Validated"
    VALID_ZERO_RECORDS = "Valid (Zero Records)"
    EMPTY = "Empty"
    INCOMPLETE = "Incomplete"
    STALE = "Stale"
    INVALID = "Invalid"
    PROCESSING_FAILED = "Processing Failed"


class ReliabilityClassification(str, Enum):
    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"
    STALE = "STALE"
    INVALID = "INVALID"
    MISSING = "MISSING"
    PROCESSING_FAILED = "PROCESSING FAILED"


class ValidationIssue(BaseModel):
    row_index: Optional[int] = None
    record_id: Optional[str] = None
    field: Optional[str] = None
    issue_type: str
    severity: str = "error"  # error | warning
    message: str


class SourceMetadata(BaseModel):
    source_name: SourceName
    file_name: Optional[str] = None
    upload_date: Optional[str] = None
    reporting_period: Optional[str] = None
    source_timestamp: Optional[str] = None
    last_processing_time: Optional[str] = None
    last_successful_ingestion_at: Optional[str] = None
    last_attempted_ingestion_at: Optional[str] = None
    record_count: int = 0
    accepted_count: int = 0
    rejected_count: int = 0
    completeness_pct: float = 0.0
    data_quality_score: float = 0.0
    status: SourceStatus = SourceStatus.MISSING
    reliability_classification: ReliabilityClassification = ReliabilityClassification.MISSING
    missing_fields: List[str] = Field(default_factory=list)
    duplicate_records: int = 0
    is_synthetic_demo: bool = False
    warnings: List[str] = Field(default_factory=list)
    errors: List[str] = Field(default_factory=list)
    recommended_actions: List[str] = Field(default_factory=list)
    issues: List[ValidationIssue] = Field(default_factory=list)

    @property
    def is_usable_for_kpi(self) -> bool:
        return self.status in {
            SourceStatus.VALIDATED,
            SourceStatus.VALID_ZERO_RECORDS,
            SourceStatus.INCOMPLETE,
            SourceStatus.STALE,
        }

    @property
    def is_fully_reliable(self) -> bool:
        return self.status in {SourceStatus.VALIDATED, SourceStatus.VALID_ZERO_RECORDS}


class SalesKPIs(BaseModel):
    available: bool = False
    reliable: bool = False
    currency: str = "INR"
    gross_revenue: Optional[float] = None
    total_discounts: Optional[float] = None
    total_revenue: Optional[float] = None  # Net revenue after discounts & valid refunds
    refund_count: int = 0
    refund_amount: float = 0.0
    zero_value_transactions: int = 0
    total_units_sold: Optional[int] = None
    total_transactions: Optional[int] = None
    average_transaction_value: Optional[float] = None
    average_selling_price: Optional[float] = None
    revenue_growth_pct: Optional[float] = None
    previous_revenue: Optional[float] = None
    revenue_by_category: Dict[str, float] = Field(default_factory=dict)
    revenue_by_product: List[Dict[str, Any]] = Field(default_factory=list)
    daily_revenue_trend: List[Dict[str, Any]] = Field(default_factory=list)
    weekly_revenue_summary: Dict[str, Any] = Field(default_factory=dict)
    best_selling_products: List[Dict[str, Any]] = Field(default_factory=list)
    lowest_performing_products: List[Dict[str, Any]] = Field(default_factory=list)
    payment_method_distribution: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    data_notes: List[str] = Field(default_factory=list)


class InventoryKPIs(BaseModel):
    available: bool = False
    reliable: bool = False
    currency: str = "INR"
    total_skus: Optional[int] = None
    total_units_on_hand: Optional[int] = None
    total_stock_valuation: Optional[float] = None
    healthy_stock_count: Optional[int] = None
    low_stock_count: Optional[int] = None
    out_of_stock_count: Optional[int] = None
    stale_records_count: Optional[int] = None
    stock_availability_pct: Optional[float] = None
    inventory_turnover: Optional[float] = None
    sales_velocity_available: bool = False
    sales_history_days: int = 0
    low_stock_products: List[Dict[str, Any]] = Field(default_factory=list)
    out_of_stock_products: List[Dict[str, Any]] = Field(default_factory=list)
    healthy_stock_products: List[Dict[str, Any]] = Field(default_factory=list)
    excess_inventory_products: List[Dict[str, Any]] = Field(default_factory=list)
    replenishment_requirements: List[Dict[str, Any]] = Field(default_factory=list)
    stock_by_category: Dict[str, int] = Field(default_factory=dict)
    stale_products: List[Dict[str, Any]] = Field(default_factory=list)
    data_notes: List[str] = Field(default_factory=list)


class WorkforceKPIs(BaseModel):
    available: bool = False
    reliable: bool = False
    scheduled_employees: Optional[int] = None
    present_employees: Optional[int] = None
    absent_employees: Optional[int] = None
    unknown_status_employees: Optional[int] = None
    attendance_percentage: Optional[float] = None
    total_hours_worked: Optional[float] = None
    attendance_by_shift: List[Dict[str, Any]] = Field(default_factory=list)
    attendance_by_department: List[Dict[str, Any]] = Field(default_factory=list)
    missing_attendance_records: List[Dict[str, Any]] = Field(default_factory=list)
    shift_coverage_exceptions: List[Dict[str, Any]] = Field(default_factory=list)
    data_notes: List[str] = Field(default_factory=list)


class FeedbackKPIs(BaseModel):
    available: bool = False
    reliable: bool = False
    total_feedback: Optional[int] = None
    average_rating: Optional[float] = None
    positive_count: Optional[int] = None
    neutral_count: Optional[int] = None
    negative_count: Optional[int] = None
    positive_pct: Optional[float] = None
    neutral_pct: Optional[float] = None
    negative_pct: Optional[float] = None
    sentiment_method: str = "Rating-based deterministic baseline"
    common_complaint_themes: List[Dict[str, Any]] = Field(default_factory=list)
    common_positive_themes: List[Dict[str, Any]] = Field(default_factory=list)
    product_complaints: List[Dict[str, Any]] = Field(default_factory=list)
    delivery_complaints: List[Dict[str, Any]] = Field(default_factory=list)
    service_complaints: List[Dict[str, Any]] = Field(default_factory=list)
    data_notes: List[str] = Field(default_factory=list)


class OperationalException(BaseModel):
    domain: str
    severity: str  # CRITICAL | WARNING | INFO
    title: str
    detail: str
    metric_ref: Optional[str] = None


class PeriodComparison(BaseModel):
    current_date: str
    previous_date: Optional[str] = None
    comparable: bool = False
    reason: str = ""
    revenue_delta: Optional[float] = None
    revenue_growth_pct: Optional[float] = None
    transactions_delta: Optional[int] = None
    units_delta: Optional[int] = None
    atv_delta: Optional[float] = None
    attendance_delta_pp: Optional[float] = None
    rating_delta: Optional[float] = None


class AnalyticsBundle(BaseModel):
    reporting_date: str
    reporting_period: str
    currency: str = "INR"
    generated_at: str
    is_synthetic_demo: bool = False
    reliability_status: str = "COMPLETE"  # COMPLETE | PARTIAL | STALE | INVALID | MISSING | INSUFFICIENT
    data_quality_score: float = 0.0
    can_support_reliable_conclusion: bool = False
    degradation_reasons: List[str] = Field(default_factory=list)
    recommended_corrective_actions: List[str] = Field(default_factory=list)
    sources: Dict[str, SourceMetadata] = Field(default_factory=dict)
    sales: SalesKPIs = Field(default_factory=SalesKPIs)
    inventory: InventoryKPIs = Field(default_factory=InventoryKPIs)
    workforce: WorkforceKPIs = Field(default_factory=WorkforceKPIs)
    feedback: FeedbackKPIs = Field(default_factory=FeedbackKPIs)
    comparison: Optional[PeriodComparison] = None
    exceptions: List[OperationalException] = Field(default_factory=list)
    data_quality_warnings: List[str] = Field(default_factory=list)
    missing_feeds: List[str] = Field(default_factory=list)


class StructuredInsight(BaseModel):
    finding: str
    supporting_evidence: str
    business_impact: str
    recommended_action: str
    priority: int = 1
    confidence: str = "HIGH"  # HIGH | MEDIUM | LOW


class OperationalRiskItem(BaseModel):
    severity: str  # CRITICAL | WARNING | EMERGING
    domain: str
    risk: str
    evidence: str


class PriorityActionItem(BaseModel):
    priority: int
    domain: str
    issue: str = ""
    action: str
    evidence: str
    expected_impact: str = ""
    limitation: str


class StructuredAIBrief(BaseModel):
    """Strict structured JSON schema required from Gemini or offline fallback."""

    mode: str = Field(description="gemini_live | offline_demo | fallback_error")
    model_used: str
    currency: str = "INR"
    generated_at: str
    is_synthetic_demo: bool
    executive_summary: str
    sales_performance: str
    inventory_alerts: str
    workforce_overview: str
    customer_feedback: str
    operational_risks: List[OperationalRiskItem] = Field(default_factory=list)
    insights: List[StructuredInsight] = Field(default_factory=list)
    key_changes: List[str] = Field(default_factory=list)
    priority_actions: List[PriorityActionItem] = Field(default_factory=list)
    data_quality: str
    data_reliability_statement: str = ""
    missing_feeds: List[str] = Field(default_factory=list)
    source_timestamps: Dict[str, Optional[str]] = Field(default_factory=dict)
    interpretations_vs_facts_note: str = (
        "Numerical KPIs above are programmatically calculated by Python. "
        "Narrative explanations below interpret only validated figures."
    )
    validation_passed: bool = True
    validation_errors: List[str] = Field(default_factory=list)


class WorkflowExecutionLog(BaseModel):
    run_id: str
    started_at: str
    finished_at: Optional[str] = None
    trigger_type: str  # manual | scheduled
    reporting_date: str
    status: str  # SUCCESS | PARTIAL | FAILED
    steps_completed: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    error_message: Optional[str] = None
    report_id: Optional[str] = None
