"""REST API v1 routes implementing the PhishGuard API contract."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from ...config import settings
from ...deps import AppContainer
from ...features.url_features import SCHEMA_VERSION, FEATURE_SCHEMA_CHECKSUM, normalize_url_string
from ...schemas.contracts import (
    AnalysisResponse,
    CombinedAnalyzeRequest,
    DriftSimulateRequest,
    ErrorDetail,
    ErrorResponse,
    MessageAnalyzeRequest,
    ReputationResult,
    SimulatorAttemptRequest,
    UrlAnalyzeRequest,
)
from ...security.upload_validator import UploadValidationError, validate_screenshot_bytes
from ...services.analysis_service import new_request_id

router = APIRouter()

ALLOWED_PLOTS: dict[str, Path] = {
    "url_evaluation": settings.models_dir / "url_catboost" / "evaluation.png",
    "url_shap": settings.models_dir / "url_catboost" / "shap_importance.png",
    "url_xgb_evaluation": settings.models_dir / "url_xgboost_baseline" / "evaluation.png",
    "msg_training_curves": settings.models_dir / "message_distilbert" / "training_curves_10ep.png",
    "msg_evaluation": settings.models_dir / "message_distilbert" / "evaluation.png",
}


def _err(status_code: int, code: str, message: str, field: str | None = None, retryable: bool = False) -> JSONResponse:
    body = ErrorResponse(
        request_id=new_request_id(),
        error=ErrorDetail(code=code, message=message, field=field, retryable=retryable),
    )
    return JSONResponse(status_code=status_code, content=body.model_dump())


_DEVICE_KEY_RE = re.compile(r"^[a-zA-Z0-9_-]{8,64}$")


def _device_key(request: Request) -> str:
    raw = request.headers.get("x-device-key", "").strip()
    return raw if _DEVICE_KEY_RE.match(raw) else "legacy"


def _container(request: Request) -> AppContainer:
    return request.app.state.container


@router.get("/health")
def health(request: Request) -> dict[str, Any]:
    c = _container(request)
    return {
        "request_id": new_request_id(),
        "status": "completed",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "service": "PhishGuard API",
        "modules": {
            "url_model": {
                "status": "available" if c.url_adapter.available else "unavailable",
                "model_id": c.url_adapter.model_id,
                "schema_version": SCHEMA_VERSION,
                "schema_checksum": FEATURE_SCHEMA_CHECKSUM,
            },
            "message_model": {
                "status": "available" if c.message_adapter.available else "unavailable",
                "model_id": c.message_adapter.model_id,
                "epochs_trained": c.message_adapter.metadata.get("epochs_trained"),
            },
            "ocr": {
                "status": "available" if c.ocr_service.is_installed else "unavailable",
                "engine": "PaddleOCR",
                "loaded": c.ocr_service.is_ready,
            },
            "reputation": {
                "status": "available" if c.reputation_service.is_configured else "unavailable",
                "provider": c.reputation_service.provider_name,
            },
            "database": {
                "status": "available",
                "history_records_saved": c.store.count_records(),
                "raw_inputs_retained": False,
            },
        },
        "policy_version": c.risk_engine.policy_version,
    }


@router.post("/analyze/url", response_model=AnalysisResponse)
def analyze_url(request: Request, payload: UrlAnalyzeRequest):
    c = _container(request)
    if not payload.url.strip():
        return _err(422, "EMPTY_URL", "Please enter a URL to check.", field="url")
    try:
        normalize_url_string(payload.url)
    except ValueError as exc:
        return _err(422, "INVALID_URL", str(exc), field="url")
    return c.analysis_service.analyze_url(
        payload.url,
        include_reputation=payload.include_reputation,
        save_history=payload.save_history,
        device_key=_device_key(request),
    )


@router.post("/analyze/message", response_model=AnalysisResponse)
def analyze_message(request: Request, payload: MessageAnalyzeRequest):
    c = _container(request)
    if not payload.text.strip():
        return _err(422, "EMPTY_MESSAGE", "Please enter message or email text to analyze.", field="text")
    return c.analysis_service.analyze_message(
        payload.text,
        extract_urls=payload.extract_urls,
        include_reputation=payload.include_reputation,
        save_history=payload.save_history,
        device_key=_device_key(request),
    )


@router.post("/analyze/screenshot", response_model=AnalysisResponse)
async def analyze_screenshot(
    request: Request,
    file: UploadFile = File(...),
    analyse_after_ocr: bool = Form(True),
    override_text: str | None = Form(None),
    include_reputation: bool = Form(False),
    save_history: bool = Form(False),
):
    c = _container(request)
    raw_bytes = await file.read(settings.max_upload_bytes + 1)
    try:
        validated = validate_screenshot_bytes(raw_bytes, file.content_type)
    except UploadValidationError as exc:
        return _err(422, exc.code, exc.message, field=exc.field)
    finally:
        # Release uploaded file stream immediately.
        await file.close()

    try:
        return c.analysis_service.analyze_screenshot(
            validated,
            analyse_after_ocr=analyse_after_ocr,
            override_text=override_text,
            include_reputation=include_reputation,
            save_history=save_history,
            device_key=_device_key(request),
        )
    finally:
        del raw_bytes


@router.post("/analyze/combined", response_model=AnalysisResponse)
def analyze_combined(request: Request, payload: CombinedAnalyzeRequest):
    c = _container(request)
    has_msg = bool(payload.message_text and payload.message_text.strip())
    clean_urls = [u.strip() for u in payload.urls if u and u.strip()]
    if not has_msg and not clean_urls:
        return _err(
            422,
            "EMPTY_COMBINED_INPUT",
            "Provide message text, at least one URL, or both for combined analysis.",
            field="message_text",
        )
    for u in clean_urls:
        try:
            normalize_url_string(u)
        except ValueError as exc:
            return _err(422, "INVALID_URL", f"Invalid URL '{u[:60]}': {exc}", field="urls")
    return c.analysis_service.analyze_combined(
        message_text=payload.message_text,
        urls=clean_urls,
        extract_urls_from_message=payload.extract_urls_from_message,
        ocr_origin=payload.ocr_origin,
        include_reputation=payload.include_reputation,
        save_history=payload.save_history,
        device_key=_device_key(request),
    )


@router.get("/reputation/{domain}")
def reputation_lookup(request: Request, domain: str):
    c = _container(request)
    try:
        normalized, meta = normalize_url_string(domain)
    except ValueError as exc:
        return _err(422, "INVALID_DOMAIN", str(exc), field="domain")
    target_domain = meta["registrable_domain"] or meta["hostname"]
    res: ReputationResult = c.reputation_service.lookup(normalized, target_domain, requested=True)
    return {
        "request_id": new_request_id(),
        "status": "completed" if res.status != "unavailable" else "partial",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "reputation": res.model_dump(),
    }


@router.get("/simulator/scenarios")
def list_scenarios(request: Request) -> dict[str, Any]:
    c = _container(request)
    data = c.simulator_service.list_scenarios()
    return {
        "request_id": new_request_id(),
        "status": "completed",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        **data,
    }


@router.post("/simulator/attempts")
def submit_attempt(request: Request, payload: SimulatorAttemptRequest):
    c = _container(request)
    try:
        graded = c.simulator_service.grade_attempt(
            scenario_id=payload.scenario_id,
            selected_signals=payload.selected_signals,
            selected_action=payload.selected_action,
        )
    except KeyError:
        return _err(404, "SCENARIO_NOT_FOUND", "The selected awareness scenario does not exist.", field="scenario_id")

    progress = None
    if payload.save_progress and payload.session_key:
        c.store.save_simulator_attempt(
            session_key=payload.session_key,
            scenario_id=payload.scenario_id,
            answer_code=payload.selected_action,
            correct=graded["correct"],
            score=graded["score"],
        )
        progress = c.store.get_simulator_progress(payload.session_key)

    return {
        "request_id": new_request_id(),
        "status": "completed",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "result": graded,
        "progress": progress,
    }


@router.get("/simulator/progress")
def get_progress(request: Request, session_key: str = Query(..., min_length=4, max_length=64)):
    c = _container(request)
    return {
        "request_id": new_request_id(),
        "status": "completed",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "progress": c.store.get_simulator_progress(session_key),
    }


@router.get("/monitoring/summary")
def monitoring_summary(request: Request) -> dict[str, Any]:
    c = _container(request)
    url_samples = c.store.fetch_drift_samples("url")
    msg_samples = c.store.fetch_drift_samples("message")
    drift = c.drift_monitor.compute_summary(
        url_samples,
        msg_samples,
        has_simulated=c.store.has_drift_simulation(),
    )
    return {
        "request_id": new_request_id(),
        "status": "completed",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "drift": drift,
        "models": c.store.list_registered_models(),
        "policy": {
            "policy_version": c.risk_engine.policy_version,
            "url_thresholds": c.risk_engine.policy.get("url_thresholds"),
            "message_thresholds": c.risk_engine.policy.get("message_thresholds"),
            "selection_method": c.risk_engine.policy.get("selection_method"),
        },
        "services": {
            "url_model": "available" if c.url_adapter.available else "unavailable",
            "message_model": "available" if c.message_adapter.available else "unavailable",
            "ocr": "available" if c.ocr_service.is_installed else "unavailable",
            "reputation": "available" if c.reputation_service.is_configured else "unavailable",
        },
    }


@router.post("/monitoring/simulate-drift")
def simulate_drift(request: Request, payload: DriftSimulateRequest):
    """Controlled drift-shift check for testing drift alerts without automatic retraining."""
    c = _container(request)
    if payload.shift_type == "reset":
        removed = c.store.clear_simulated_drift()
        return {
            "request_id": new_request_id(),
            "status": "completed",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "action": "reset",
            "removed_rows": removed,
        }

    rng = np.random.default_rng(7)
    if payload.shift_type == "long_urls_with_symbols":
        for _ in range(35):
            c.store.record_drift_samples(
                "url",
                {
                    "url_length": float(rng.uniform(110, 210)),
                    "hostname_length": float(rng.uniform(35, 70)),
                    "special_char_ratio": float(rng.uniform(0.24, 0.42)),
                    "digit_ratio": float(rng.uniform(0.18, 0.35)),
                    "hostname_entropy": float(rng.uniform(3.9, 4.7)),
                    "subdomain_count": float(rng.integers(2, 6)),
                    "_model_probability": float(rng.uniform(0.78, 0.99)),
                },
                is_simulated=True,
            )
    else:
        for _ in range(35):
            c.store.record_drift_samples(
                "message",
                {
                    "char_length": float(rng.uniform(2200, 4800)),
                    "_model_probability": float(rng.uniform(0.75, 0.98)),
                },
                is_simulated=True,
            )

    return {
        "request_id": new_request_id(),
        "status": "completed",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "action": "simulated_shift_injected",
        "shift_type": payload.shift_type,
        "note": "Synthetic shifted feature samples added for drift-alert verification. No model retraining triggered.",
    }


@router.get("/models/metrics")
def model_metrics(request: Request) -> dict[str, Any]:
    """Return real measured evaluation metrics, epoch history, and dataset audit."""
    def _load(rel: str):
        p = settings.models_dir / rel
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    return {
        "request_id": new_request_id(),
        "status": "completed",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset_audit": _load("dataset_audit.json"),
        "url_catboost": _load("url_catboost/metadata.json"),
        "url_xgboost": _load("url_xgboost_baseline/metadata.json"),
        "message_distilbert": _load("message_distilbert/metadata.json"),
        "message_tfidf": _load("message_tfidf_baseline/metadata.json"),
        "risk_policy": _load("risk_policy_v1.json"),
        "plots": {k: v.exists() for k, v in ALLOWED_PLOTS.items()},
    }


@router.get("/models/plots/{plot_key}")
def get_plot(plot_key: str):
    path = ALLOWED_PLOTS.get(plot_key)
    if not path or not path.exists():
        raise HTTPException(status_code=404, detail="Evaluation plot not available.")
    return FileResponse(str(path), media_type="image/png")


@router.get("/history")
def list_history(
    request: Request,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    c = _container(request)
    items, total = c.store.list_history(limit=limit, offset=offset, device_key=_device_key(request))
    return {
        "request_id": new_request_id(),
        "status": "completed",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total": total,
        "items": items,
        "privacy_note": "Only user-approved redacted metadata is stored. Raw URLs, messages, and screenshots are never saved.",
    }


@router.delete("/history")
def clear_history(request: Request):
    c = _container(request)
    deleted = c.store.clear_history(device_key=_device_key(request))
    return {
        "request_id": new_request_id(),
        "status": "completed",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "deleted_count": deleted,
    }


@router.delete("/history/{request_id}")
def delete_history_item(request: Request, request_id: str):
    c = _container(request)
    ok = c.store.delete_history_item(request_id, device_key=_device_key(request))
    if not ok:
        return _err(404, "HISTORY_NOT_FOUND", "Saved metadata entry not found.", field="request_id")
    return {
        "request_id": new_request_id(),
        "status": "completed",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "deleted_request_id": request_id,
    }
