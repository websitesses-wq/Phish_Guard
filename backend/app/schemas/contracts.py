"""Pydantic request and response contracts matching the API specification."""

from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field

ModuleStatus = Literal["completed", "not_requested", "not_checked", "unavailable", "failed", "partial"]
RiskCategory = Literal["LOW", "MEDIUM", "HIGH"]
InputType = Literal["url", "message", "screenshot", "combined"]
ReputationState = Literal["malicious", "no_result", "unavailable", "not_requested"]


class ErrorDetail(BaseModel):
    code: str
    message: str
    field: Optional[str] = None
    retryable: bool = False


class ErrorResponse(BaseModel):
    request_id: str
    status: Literal["error"] = "error"
    error: ErrorDetail


class EvidenceItem(BaseModel):
    source_module: str
    finding_code: str
    summary: str
    severity: Optional[Literal["info", "low", "medium", "high"]] = None
    attribution: Optional[dict[str, Any]] = None
    origin: str


class RecommendationItem(BaseModel):
    code: str
    priority: Literal["low", "medium", "high"]
    text: str
    trigger_evidence: list[str] = Field(default_factory=list)


class RiskSummary(BaseModel):
    category: RiskCategory
    score: Optional[float] = None
    rationale: str = ""
    is_partial: bool = False


class ReputationResult(BaseModel):
    provider: Optional[str] = None
    domain_queried: Optional[str] = None
    status: ReputationState
    detail: str
    checked_at: Optional[str] = None
    cached: bool = False


class ShapFeatureItem(BaseModel):
    feature: str
    label: str
    value: float
    shap_value: float
    direction: Literal["increases_risk", "decreases_risk", "neutral"]
    explanation: str


class UrlAnalysisDetail(BaseModel):
    normalized_url: str
    origin: str = "user_submitted_url"
    parsed: dict[str, Any]
    phishing_probability: Optional[float] = None
    model_verdict: Optional[Literal["phishing_likely", "legitimate_likely"]] = None
    risk_category: Optional[RiskCategory] = None
    shap_base_value: Optional[float] = None
    shap_features: list[ShapFeatureItem] = Field(default_factory=list)
    reputation: ReputationResult
    module_status: ModuleStatus = "completed"
    error_message: Optional[str] = None


class TokenAttributionItem(BaseModel):
    token: str
    score: float
    direction: Literal["increases_risk", "decreases_risk", "neutral"]


class TacticIndicatorItem(BaseModel):
    tactic: str
    label: str
    detected: bool
    source: Literal["indicator_rules_only"] = "indicator_rules_only"
    matched_phrases: list[str] = Field(default_factory=list)
    explanation: str


class MessageAnalysisDetail(BaseModel):
    origin: str = "user_submitted_message"
    char_count: int
    suspicious_probability: Optional[float] = None
    model_verdict: Optional[Literal["suspicious", "legitimate"]] = None
    risk_category: Optional[RiskCategory] = None
    token_attribution_status: str = "unavailable"
    token_attribution_note: str = (
        "Token attribution reflects model behavior only and does not prove a word is malicious."
    )
    token_attributions: list[TokenAttributionItem] = Field(default_factory=list)
    tactic_indicators: list[TacticIndicatorItem] = Field(default_factory=list)
    tactic_source_note: str = (
        "Rule-based indicators only; uploaded datasets contain binary ham/spam labels without multi-label tactic annotations."
    )
    embedded_urls: list[str] = Field(default_factory=list)
    module_status: ModuleStatus = "completed"
    error_message: Optional[str] = None


class OcrDetail(BaseModel):
    status: ModuleStatus
    engine: str = "PaddleOCR"
    extracted_text: str = ""
    avg_confidence: Optional[float] = None
    line_count: int = 0
    lines: list[dict[str, Any]] = Field(default_factory=list)
    image_width: Optional[int] = None
    image_height: Optional[int] = None
    image_deleted: bool = True
    caveat: str = (
        "Text was extracted by OCR from an uploaded image. Recognition errors can affect downstream predictions; "
        "review and correct the text before relying on the result."
    )
    error_message: Optional[str] = None


class AnalysisResponse(BaseModel):
    request_id: str
    status: Literal["completed", "partial"]
    generated_at: str
    input_type: InputType
    safe_summary: str
    model_versions: dict[str, Optional[str]]
    module_statuses: dict[str, ModuleStatus]
    risk: RiskSummary
    evidence: list[EvidenceItem]
    recommendations: list[RecommendationItem]
    url_results: list[UrlAnalysisDetail] = Field(default_factory=list)
    message_result: Optional[MessageAnalysisDetail] = None
    ocr_result: Optional[OcrDetail] = None
    reputation_results: list[ReputationResult] = Field(default_factory=list)
    history_saved: bool = False
    disclaimer: str


# Request bodies
class UrlAnalyzeRequest(BaseModel):
    url: str = Field(..., min_length=1, max_length=2048)
    include_reputation: bool = False
    save_history: bool = False


class MessageAnalyzeRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=15000)
    extract_urls: bool = True
    include_reputation: bool = False
    save_history: bool = False


class CombinedAnalyzeRequest(BaseModel):
    message_text: Optional[str] = Field(default=None, max_length=15000)
    urls: list[str] = Field(default_factory=list, max_length=10)
    extract_urls_from_message: bool = True
    ocr_origin: bool = False
    include_reputation: bool = False
    save_history: bool = False


class SimulatorAttemptRequest(BaseModel):
    scenario_id: str = Field(..., min_length=1, max_length=64)
    selected_signals: list[str] = Field(default_factory=list)
    selected_action: str = Field(..., min_length=1, max_length=64)
    session_key: Optional[str] = Field(default=None, max_length=64)
    save_progress: bool = False


class DriftSimulateRequest(BaseModel):
    shift_type: Literal["long_urls_with_symbols", "short_urgent_messages", "reset"] = "long_urls_with_symbols"
