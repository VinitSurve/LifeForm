"""Shared domain schemas aligned with packages/contracts/lifeform-domain.json."""

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field

MeasurementUnitSystem = Literal["metric", "imperial"]
BiologicalSexContext = Literal["unspecified", "female", "male", "intersex"]
VerificationStatus = Literal["unverified_ocr", "user_verified", "manual_entry", "device_imported"]
SimulationMode = Literal["evidence_based", "exploratory"]
BodySystem = Literal[
    "skeletal",
    "muscular",
    "cardiovascular",
    "nervous",
    "respiratory",
    "digestive",
    "urinary",
    "reproductive",
]


class MeasurementPoint(BaseModel):
    metric_type: Literal[
        "height_cm",
        "weight_kg",
        "systolic_mmhg",
        "diastolic_mmhg",
        "heart_rate_bpm",
        "fasting_glucose_mg_dl",
        "hba1c_pct",
        "total_cholesterol_mg_dl",
        "daily_steps",
        "sleep_hours",
    ]
    value: float = Field(..., gt=0)
    unit: str = Field(..., min_length=1, max_length=32)
    recorded_at: datetime
    source: str = Field(..., min_length=1, max_length=120)
    verification_status: VerificationStatus = "manual_entry"
    reference_low: float | None = None
    reference_high: float | None = None


class BaselineRequest(BaseModel):
    height_cm: float | None = Field(default=None, ge=40, le=260)
    weight_kg: float | None = Field(default=None, ge=2, le=450)
    measurements: list[MeasurementPoint] = Field(default_factory=list)


class MetricSummary(BaseModel):
    metric_type: str
    unit: str
    count: int
    latest_value: float
    latest_recorded_at: datetime
    latest_source: str
    latest_verification_status: VerificationStatus
    baseline_mean: float
    baseline_median: float
    min_value: float
    max_value: float
    delta_from_previous: float | None = None
    trend_direction: Literal["increasing", "decreasing", "stable", "insufficient_data"]
    trend_slope_per_day: float | None = None
    data_completeness: Literal["insufficient", "limited", "adequate"]
    reference_range: str | None = None
    context_note: str


class BMIContext(BaseModel):
    bmi: float
    category_context: str
    limitations: str


class BaselineResponse(BaseModel):
    bmi_context: BMIContext | None = None
    summaries: list[MetricSummary]
    warnings: list[str] = Field(default_factory=list)


class ExtractedLabValue(BaseModel):
    field_id: str
    name: str
    value: float | None = None
    raw_value: str
    unit: str | None = None
    reference_range: str | None = None
    document_source: str
    page_number: int = Field(..., ge=1)
    extraction_confidence: float = Field(..., ge=0.0, le=1.0)
    verification_status: Literal["unverified_ocr"] = "unverified_ocr"


class OCRExtractionResponse(BaseModel):
    document_name: str
    file_type: Literal["pdf", "image"]
    page_count: int
    ocr_engine: str
    raw_text_preview: str
    extracted_values: list[ExtractedLabValue]
    requires_user_review: bool = True
    notice: str = "OCR outputs are unverified guesses until reviewed and confirmed by the user."


class WhatIfRequest(BaseModel):
    scenario_type: Literal["sugar_intake", "daily_walking", "sleep_duration", "calorie_balance"]
    mode: SimulationMode
    duration_days: int = Field(default=30, ge=1, le=365)
    daily_added_sugar_g: float | None = Field(default=None, ge=0, le=500)
    baseline_steps_per_day: int | None = Field(default=None, ge=0, le=60000)
    target_steps_per_day: int | None = Field(default=None, ge=0, le=60000)
    baseline_sleep_hours: float | None = Field(default=None, ge=0, le=24)
    target_sleep_hours: float | None = Field(default=None, ge=0, le=24)
    daily_calorie_delta_kcal: float | None = Field(default=None, ge=-2000, le=2000)
    current_weight_kg: float | None = Field(default=None, ge=2, le=450)
    historical_points: list[MeasurementPoint] = Field(default_factory=list)


class WhatIfResponse(BaseModel):
    scenario_type: str
    mode: SimulationMode
    duration_days: int
    calculated_metrics: dict[str, float | str]
    guideline_comparisons: list[str]
    scientific_context: list[str]
    historical_context: str
    assumptions: list[str]
    cannot_predict: list[str]
    references: list[dict[str, str]]
    disclaimer: str


class AIExplainRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=600)
    topic: Literal["lab_result", "anatomy_structure", "body_system", "historical_trend", "measurement_comparison"]
    user_facts: list[str] = Field(default_factory=list)
    unverified_extractions: list[str] = Field(default_factory=list)
    context_metrics: list[MeasurementPoint] = Field(default_factory=list)
    structure_name: str | None = None


class AIExplainResponse(BaseModel):
    provider_used: str
    user_provided_facts: list[str]
    extracted_unverified_values: list[str]
    reference_information: list[str]
    model_generated_interpretation: str
    citations: list[dict[str, str]]
    safety_notice: str
