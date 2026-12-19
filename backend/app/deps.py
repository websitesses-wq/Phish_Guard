"""Shared application service container initialized once at startup."""

from __future__ import annotations

from dataclasses import dataclass

from .config import settings
from .explainability.shap_url import UrlShapExplainer
from .explainability.token_attribution import MessageTokenExplainer
from .features.url_features import SCHEMA_VERSION
from .models.adapters import (
    MessageModelAdapter,
    URLModelAdapter,
    load_message_adapter,
    load_risk_policy,
    load_url_adapter,
)
from .monitoring.drift import DriftMonitor
from .persistence.db import MetadataStore
from .security.rate_limit import RateLimiter
from .services.analysis_service import AnalysisService
from .services.ocr_service import OcrService
from .services.reputation_service import ReputationService
from .services.risk_engine import RiskEngine
from .services.simulator_service import SimulatorService


@dataclass
class AppContainer:
    store: MetadataStore
    url_adapter: URLModelAdapter
    message_adapter: MessageModelAdapter
    ocr_service: OcrService
    reputation_service: ReputationService
    risk_engine: RiskEngine
    analysis_service: AnalysisService
    simulator_service: SimulatorService
    drift_monitor: DriftMonitor
    rate_limiter: RateLimiter


def build_container() -> AppContainer:
    store = MetadataStore()
    url_adapter = load_url_adapter()
    message_adapter = load_message_adapter()
    policy = load_risk_policy()

    if url_adapter.available:
        store.register_model(
            model_id=url_adapter.model_id,
            task="url_phishing_classification",
            version=url_adapter.model_id,
            artifact_checksum=url_adapter.metadata.get("artifact_sha256"),
            feature_schema=SCHEMA_VERSION,
            active=True,
        )
    if message_adapter.available:
        store.register_model(
            model_id=message_adapter.model_id,
            task="message_suspicious_classification",
            version=message_adapter.model_id,
            artifact_checksum=message_adapter.metadata.get("weights_sha256"),
            feature_schema="distilbert-tokenizer",
            active=True,
        )
    store.register_policy(
        policy_id=str(policy.get("policy_version", "risk-policy-v1")),
        version=str(policy.get("policy_version", "risk-policy-v1")),
        config_ref="validation_selected_thresholds",
        approved_at=str(policy.get("created_at", "")),
    )

    shap_explainer = UrlShapExplainer(url_adapter.raw_model() if url_adapter.available else None)
    token_explainer = MessageTokenExplainer(message_adapter)
    ocr_service = OcrService()
    reputation_service = ReputationService(store)
    risk_engine = RiskEngine(policy)
    analysis_service = AnalysisService(
        store=store,
        url_adapter=url_adapter,
        message_adapter=message_adapter,
        shap_explainer=shap_explainer,
        token_explainer=token_explainer,
        ocr_service=ocr_service,
        reputation_service=reputation_service,
        risk_engine=risk_engine,
    )
    simulator_service = SimulatorService()
    drift_monitor = DriftMonitor(settings.models_dir / "reference_stats.json")
    rate_limiter = RateLimiter(max_requests=settings.rate_limit_rpm, window_seconds=60.0)

    return AppContainer(
        store=store,
        url_adapter=url_adapter,
        message_adapter=message_adapter,
        ocr_service=ocr_service,
        reputation_service=reputation_service,
        risk_engine=risk_engine,
        analysis_service=analysis_service,
        simulator_service=simulator_service,
        drift_monitor=drift_monitor,
        rate_limiter=rate_limiter,
    )
