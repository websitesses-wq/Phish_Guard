"""Orchestrates URL, message, screenshot, and combined phishing analyses."""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from typing import Any

from ..explainability.shap_url import UrlShapExplainer
from ..explainability.tactic_rules import detect_tactic_indicators
from ..explainability.token_attribution import MessageTokenExplainer
from ..features.text_utils import extract_embedded_urls, normalize_message_text
from ..features.url_features import SCHEMA_VERSION, extract_url_features
from ..models.adapters import MessageModelAdapter, URLModelAdapter
from ..persistence.db import MetadataStore
from ..schemas.contracts import (
    AnalysisResponse,
    EvidenceItem,
    MessageAnalysisDetail,
    ModuleStatus,
    OcrDetail,
    ReputationResult,
    UrlAnalysisDetail,
)
from ..security.redaction import redact_message_summary, redact_url_summary
from ..security.upload_validator import ValidatedImage
from .ocr_service import OcrService
from .reputation_service import ReputationService
from .risk_engine import RiskEngine


def new_request_id() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"pg_{stamp}_{uuid.uuid4().hex[:8]}"


class AnalysisService:
    def __init__(
        self,
        *,
        store: MetadataStore,
        url_adapter: URLModelAdapter,
        message_adapter: MessageModelAdapter,
        shap_explainer: UrlShapExplainer,
        token_explainer: MessageTokenExplainer,
        ocr_service: OcrService,
        reputation_service: ReputationService,
        risk_engine: RiskEngine,
    ) -> None:
        self.store = store
        self.url_adapter = url_adapter
        self.message_adapter = message_adapter
        self.shap_explainer = shap_explainer
        self.token_explainer = token_explainer
        self.ocr_service = ocr_service
        self.reputation_service = reputation_service
        self.risk_engine = risk_engine

    def _model_versions(self) -> dict[str, str | None]:
        return {
            "url_model": self.url_adapter.model_id if self.url_adapter.available else None,
            "message_model": self.message_adapter.model_id if self.message_adapter.available else None,
            "feature_schema": SCHEMA_VERSION,
            "risk_policy": self.risk_engine.policy_version,
        }

    def _analyze_single_url(
        self,
        raw_url: str,
        *,
        origin: str,
        include_reputation: bool,
        evidence_out: list[EvidenceItem],
        reputation_out: list[ReputationResult],
        module_events: list[dict[str, Any]],
    ) -> UrlAnalysisDetail:
        t0 = time.perf_counter()
        features, meta = extract_url_features(raw_url)
        normalized = meta["normalized_url"]
        domain = meta["registrable_domain"] or meta["hostname"]

        rep = self.reputation_service.lookup(normalized, domain, requested=include_reputation)
        reputation_out.append(rep)
        if rep.status == "malicious":
            evidence_out.append(EvidenceItem(
                source_module="reputation",
                finding_code="REPUTATION_MALICIOUS",
                summary=f"External provider ({rep.provider}) reported malicious indicators for {domain}.",
                severity="high",
                attribution={"provider": rep.provider, "domain": domain},
                origin=origin,
            ))
        elif rep.status == "no_result":
            evidence_out.append(EvidenceItem(
                source_module="reputation",
                finding_code="REPUTATION_NO_RESULT",
                summary=f"No reputation record returned for {domain}. Not proof of safety.",
                severity="info",
                attribution={"provider": rep.provider, "domain": domain},
                origin=origin,
            ))
        elif rep.status == "unavailable":
            evidence_out.append(EvidenceItem(
                source_module="reputation",
                finding_code="REPUTATION_UNAVAILABLE",
                summary=f"External reputation lookup unavailable for {domain} (not checked).",
                severity="info",
                attribution={"domain": domain},
                origin=origin,
            ))

        if not self.url_adapter.available:
            module_events.append({
                "module_name": "url_model",
                "status": "unavailable",
                "duration_ms": round((time.perf_counter() - t0) * 1000, 2),
            })
            return UrlAnalysisDetail(
                normalized_url=normalized,
                origin=origin,
                parsed=meta,
                reputation=rep,
                module_status="unavailable",
                error_message="URL classifier artifact is not loaded.",
            )

        try:
            prob = self.url_adapter.predict_proba(features)
            base_val, shap_items = self.shap_explainer.explain(features, top_k=8)
            risk_cat = self.risk_engine.classify_url_prob(prob)
            verdict = "phishing_likely" if prob >= 0.5 else "legitimate_likely"

            # Record anonymized numerical features for drift monitoring (never raw URL).
            drift_feats = {
                "url_length": features["url_length"],
                "hostname_length": features["hostname_length"],
                "special_char_ratio": features["special_char_ratio"],
                "digit_ratio": features["digit_ratio"],
                "hostname_entropy": features["hostname_entropy"],
                "subdomain_count": features["subdomain_count"],
                "_model_probability": prob,
            }
            self.store.record_drift_samples("url", drift_feats, is_simulated=False)

            sev = "high" if risk_cat == "HIGH" else ("medium" if risk_cat == "MEDIUM" else "low")
            evidence_out.append(EvidenceItem(
                source_module="url_model",
                finding_code=f"URL_RISK_{risk_cat}",
                summary=(
                    f"URL classifier estimated {prob * 100:.1f}% phishing probability for {meta['hostname']} "
                    f"(category: {risk_cat})."
                ),
                severity=sev,
                attribution={"probability": round(prob, 4), "hostname": meta["hostname"]},
                origin=origin,
            ))
            for item in shap_items[:3]:
                if item.direction == "increases_risk":
                    evidence_out.append(EvidenceItem(
                        source_module="url_shap",
                        finding_code=f"SHAP_{item.feature.upper()}",
                        summary=item.explanation,
                        severity="medium" if risk_cat != "LOW" else "info",
                        attribution={"feature": item.feature, "value": item.value, "shap_value": item.shap_value},
                        origin=origin,
                    ))

            module_events.append({
                "module_name": "url_model",
                "status": "completed",
                "duration_ms": round((time.perf_counter() - t0) * 1000, 2),
            })
            return UrlAnalysisDetail(
                normalized_url=normalized,
                origin=origin,
                parsed=meta,
                phishing_probability=round(prob, 4),
                model_verdict=verdict,
                risk_category=risk_cat,
                shap_base_value=base_val,
                shap_features=shap_items,
                reputation=rep,
                module_status="completed",
            )
        except Exception as exc:
            module_events.append({
                "module_name": "url_model",
                "status": "failed",
                "duration_ms": round((time.perf_counter() - t0) * 1000, 2),
            })
            return UrlAnalysisDetail(
                normalized_url=normalized,
                origin=origin,
                parsed=meta,
                reputation=rep,
                module_status="failed",
                error_message=f"URL inference failed: {type(exc).__name__}",
            )

    def _analyze_message_text(
        self,
        raw_text: str,
        *,
        origin: str,
        extract_urls: bool,
        evidence_out: list[EvidenceItem],
        module_events: list[dict[str, Any]],
    ) -> MessageAnalysisDetail:
        t0 = time.perf_counter()
        cleaned = normalize_message_text(raw_text)
        embedded_urls = extract_embedded_urls(cleaned) if extract_urls else []
        tactics = detect_tactic_indicators(cleaned)

        for tac in tactics:
            if tac.detected:
                evidence_out.append(EvidenceItem(
                    source_module="tactic_rules",
                    finding_code=f"TACTIC_{tac.tactic.upper()}",
                    summary=f"Rule indicator matched '{tac.label}': {', '.join(tac.matched_phrases[:3])}. (Indicator rules only.)",
                    severity="medium" if tac.tactic in ("secrecy", "threat", "credential_request", "payment_pressure") else "info",
                    attribution={"source": "indicator_rules_only", "phrases": tac.matched_phrases},
                    origin=origin,
                ))

        if not self.message_adapter.available:
            module_events.append({
                "module_name": "message_model",
                "status": "unavailable",
                "duration_ms": round((time.perf_counter() - t0) * 1000, 2),
            })
            return MessageAnalysisDetail(
                origin=origin,
                char_count=len(cleaned),
                tactic_indicators=tactics,
                embedded_urls=embedded_urls,
                module_status="unavailable",
                error_message="DistilBERT message model artifact is not loaded.",
            )

        try:
            prob = self.message_adapter.predict_proba(cleaned)
            risk_cat = self.risk_engine.classify_message_prob(prob)
            verdict = "suspicious" if prob >= 0.5 else "legitimate"
            attr_status, token_attrs = self.token_explainer.explain(cleaned)

            self.store.record_drift_samples(
                "message",
                {"char_length": float(len(cleaned)), "_model_probability": prob},
                is_simulated=False,
            )

            sev = "high" if risk_cat == "HIGH" else ("medium" if risk_cat == "MEDIUM" else "low")
            evidence_out.append(EvidenceItem(
                source_module="message_model",
                finding_code=f"MSG_RISK_{risk_cat}",
                summary=(
                    f"Message classifier estimated {prob * 100:.1f}% suspicious probability "
                    f"(category: {risk_cat}, {len(cleaned)} chars)."
                ),
                severity=sev,
                attribution={"probability": round(prob, 4), "char_count": len(cleaned)},
                origin=origin,
            ))

            module_events.append({
                "module_name": "message_model",
                "status": "completed",
                "duration_ms": round((time.perf_counter() - t0) * 1000, 2),
            })
            return MessageAnalysisDetail(
                origin=origin,
                char_count=len(cleaned),
                suspicious_probability=round(prob, 4),
                model_verdict=verdict,
                risk_category=risk_cat,
                token_attribution_status=attr_status,
                token_attributions=token_attrs,
                tactic_indicators=tactics,
                embedded_urls=embedded_urls,
                module_status="completed",
            )
        except Exception as exc:
            module_events.append({
                "module_name": "message_model",
                "status": "failed",
                "duration_ms": round((time.perf_counter() - t0) * 1000, 2),
            })
            return MessageAnalysisDetail(
                origin=origin,
                char_count=len(cleaned),
                tactic_indicators=tactics,
                embedded_urls=embedded_urls,
                module_status="failed",
                error_message=f"Message inference failed: {type(exc).__name__}",
            )

    def _finalize(
        self,
        *,
        request_id: str,
        input_type: str,
        safe_summary: str,
        module_statuses: dict[str, ModuleStatus],
        url_results: list[UrlAnalysisDetail],
        message_result: MessageAnalysisDetail | None,
        ocr_result: OcrDetail | None,
        reputation_results: list[ReputationResult],
        evidence: list[EvidenceItem],
        module_events: list[dict[str, Any]],
        save_history: bool,
        device_key: str = "legacy",
    ) -> AnalysisResponse:
        risk, recs = self.risk_engine.aggregate(
            url_results=url_results,
            message_result=message_result,
            reputation_results=reputation_results,
            module_statuses=module_statuses,
            evidence=evidence,
        )
        now_iso = datetime.now(timezone.utc).isoformat()
        status = "partial" if risk.is_partial else "completed"
        versions = self._model_versions()

        history_saved = False
        if save_history:
            self.store.save_analysis_metadata(
                request_id=request_id,
                device_key=device_key,
                input_type=input_type,
                safe_summary=safe_summary,
                created_at=now_iso,
                risk_category=risk.category,
                status=status,
                model_versions=versions,
                policy_version=self.risk_engine.policy_version,
                evidence_items=[e.model_dump() for e in evidence],
                module_events=module_events,
            )
            history_saved = True

        return AnalysisResponse(
            request_id=request_id,
            status=status,
            generated_at=now_iso,
            input_type=input_type,
            safe_summary=safe_summary,
            model_versions=versions,
            module_statuses=module_statuses,
            risk=risk,
            evidence=evidence,
            recommendations=recs,
            url_results=url_results,
            message_result=message_result,
            ocr_result=ocr_result,
            reputation_results=reputation_results,
            history_saved=history_saved,
            disclaimer=self.risk_engine.disclaimer,
        )

    def analyze_url(
        self,
        raw_url: str,
        include_reputation: bool = False,
        save_history: bool = False,
        device_key: str = "legacy",
    ) -> AnalysisResponse:
        req_id = new_request_id()
        evidence: list[EvidenceItem] = []
        reps: list[ReputationResult] = []
        events: list[dict[str, Any]] = []
        url_res = self._analyze_single_url(
            raw_url,
            origin="user_submitted_url",
            include_reputation=include_reputation,
            evidence_out=evidence,
            reputation_out=reps,
            module_events=events,
        )
        rep_status: ModuleStatus = (
            "not_requested"
            if url_res.reputation.status == "not_requested"
            else ("unavailable" if url_res.reputation.status == "unavailable" else "completed")
        )
        statuses: dict[str, ModuleStatus] = {
            "url_model": url_res.module_status,
            "message_model": "not_requested",
            "ocr": "not_requested",
            "reputation": rep_status,
        }
        return self._finalize(
            request_id=req_id,
            input_type="url",
            safe_summary=redact_url_summary(url_res.normalized_url),
            module_statuses=statuses,
            url_results=[url_res],
            message_result=None,
            ocr_result=None,
            reputation_results=reps,
            evidence=evidence,
            module_events=events,
            save_history=save_history,
            device_key=device_key,
        )

    def analyze_message(
        self,
        raw_text: str,
        extract_urls: bool = True,
        include_reputation: bool = False,
        save_history: bool = False,
        ocr_origin: bool = False,
        device_key: str = "legacy",
    ) -> AnalysisResponse:
        req_id = new_request_id()
        evidence: list[EvidenceItem] = []
        reps: list[ReputationResult] = []
        events: list[dict[str, Any]] = []
        msg_origin = "ocr_extracted_text" if ocr_origin else "user_submitted_message"
        url_origin = "ocr_extracted_url" if ocr_origin else "message_embedded_url"

        msg_res = self._analyze_message_text(
            raw_text,
            origin=msg_origin,
            extract_urls=extract_urls,
            evidence_out=evidence,
            module_events=events,
        )
        url_results: list[UrlAnalysisDetail] = []
        for u in msg_res.embedded_urls:
            try:
                url_results.append(self._analyze_single_url(
                    u,
                    origin=url_origin,
                    include_reputation=include_reputation,
                    evidence_out=evidence,
                    reputation_out=reps,
                    module_events=events,
                ))
            except ValueError:
                continue

        url_status: ModuleStatus = "not_requested"
        if url_results:
            sts = {u.module_status for u in url_results}
            url_status = "completed" if sts == {"completed"} else ("partial" if "completed" in sts else next(iter(sts)))
        rep_status: ModuleStatus = "not_requested"
        if include_reputation and url_results:
            rep_status = "unavailable" if any(r.status == "unavailable" for r in reps) else "completed"

        statuses: dict[str, ModuleStatus] = {
            "url_model": url_status,
            "message_model": msg_res.module_status,
            "ocr": "completed" if ocr_origin else "not_requested",
            "reputation": rep_status,
        }
        return self._finalize(
            request_id=req_id,
            input_type="screenshot" if ocr_origin else "message",
            safe_summary=redact_message_summary(msg_res.char_count, len(url_results), ocr_origin=ocr_origin),
            module_statuses=statuses,
            url_results=url_results,
            message_result=msg_res,
            ocr_result=None,
            reputation_results=reps,
            evidence=evidence,
            module_events=events,
            save_history=save_history,
            device_key=device_key,
        )

    def analyze_screenshot(
        self,
        validated: ValidatedImage,
        *,
        analyse_after_ocr: bool = True,
        override_text: str | None = None,
        include_reputation: bool = False,
        save_history: bool = False,
        device_key: str = "legacy",
    ) -> AnalysisResponse:
        req_id = new_request_id()
        evidence: list[EvidenceItem] = []
        reps: list[ReputationResult] = []
        events: list[dict[str, Any]] = []

        t0 = time.perf_counter()
        ocr_res = self.ocr_service.extract_text(validated)
        events.append({
            "module_name": "ocr",
            "status": ocr_res.status,
            "duration_ms": round((time.perf_counter() - t0) * 1000, 2),
        })
        if ocr_res.status == "completed":
            conf_str = f" (avg confidence {ocr_res.avg_confidence * 100:.0f}%)" if ocr_res.avg_confidence is not None else ""
            evidence.append(EvidenceItem(
                source_module="ocr",
                finding_code="OCR_EXTRACTED",
                summary=f"PaddleOCR extracted {ocr_res.line_count} text line(s){conf_str} from uploaded screenshot.",
                severity="info",
                attribution={"avg_confidence": ocr_res.avg_confidence, "line_count": ocr_res.line_count},
                origin="ocr_extracted_text",
            ))
        else:
            evidence.append(EvidenceItem(
                source_module="ocr",
                finding_code=f"OCR_{ocr_res.status.upper()}",
                summary=ocr_res.error_message or "OCR could not extract text from the image.",
                severity="info",
                origin="ocr_uploaded_image",
            ))

        text_to_use = normalize_message_text(override_text if override_text is not None else ocr_res.extracted_text)
        msg_res: MessageAnalysisDetail | None = None
        url_results: list[UrlAnalysisDetail] = []

        if analyse_after_ocr and text_to_use:
            msg_res = self._analyze_message_text(
                text_to_use,
                origin="ocr_extracted_text",
                extract_urls=True,
                evidence_out=evidence,
                module_events=events,
            )
            for u in msg_res.embedded_urls:
                try:
                    url_results.append(self._analyze_single_url(
                        u,
                        origin="ocr_extracted_url",
                        include_reputation=include_reputation,
                        evidence_out=evidence,
                        reputation_out=reps,
                        module_events=events,
                    ))
                except ValueError:
                    continue

        url_status: ModuleStatus = "not_requested"
        if url_results:
            sts = {u.module_status for u in url_results}
            url_status = "completed" if sts == {"completed"} else ("partial" if "completed" in sts else next(iter(sts)))
        rep_status: ModuleStatus = "not_requested"
        if include_reputation and url_results:
            rep_status = "unavailable" if any(r.status == "unavailable" for r in reps) else "completed"

        statuses: dict[str, ModuleStatus] = {
            "url_model": url_status,
            "message_model": msg_res.module_status if msg_res else ("not_checked" if analyse_after_ocr else "not_requested"),
            "ocr": ocr_res.status,
            "reputation": rep_status,
        }
        summary = (
            redact_message_summary(len(text_to_use), len(url_results), ocr_origin=True)
            if text_to_use
            else f"Screenshot OCR ({ocr_res.status})"
        )
        return self._finalize(
            request_id=req_id,
            input_type="screenshot",
            safe_summary=summary,
            module_statuses=statuses,
            url_results=url_results,
            message_result=msg_res,
            ocr_result=ocr_res,
            reputation_results=reps,
            evidence=evidence,
            module_events=events,
            save_history=save_history,
            device_key=device_key,
        )

    def analyze_combined(
        self,
        *,
        message_text: str | None,
        urls: list[str],
        extract_urls_from_message: bool = True,
        ocr_origin: bool = False,
        include_reputation: bool = False,
        save_history: bool = False,
        device_key: str = "legacy",
    ) -> AnalysisResponse:
        req_id = new_request_id()
        evidence: list[EvidenceItem] = []
        reps: list[ReputationResult] = []
        events: list[dict[str, Any]] = []

        msg_res: MessageAnalysisDetail | None = None
        url_results: list[UrlAnalysisDetail] = []
        seen_urls: set[str] = set()

        if message_text and message_text.strip():
            msg_origin = "ocr_extracted_text" if ocr_origin else "user_submitted_message"
            msg_res = self._analyze_message_text(
                message_text,
                origin=msg_origin,
                extract_urls=extract_urls_from_message,
                evidence_out=evidence,
                module_events=events,
            )
            emb_origin = "ocr_extracted_url" if ocr_origin else "message_embedded_url"
            for u in msg_res.embedded_urls:
                key = u.lower()
                if key in seen_urls:
                    continue
                seen_urls.add(key)
                try:
                    url_results.append(self._analyze_single_url(
                        u,
                        origin=emb_origin,
                        include_reputation=include_reputation,
                        evidence_out=evidence,
                        reputation_out=reps,
                        module_events=events,
                    ))
                except ValueError:
                    continue

        for raw_u in urls:
            if not raw_u or not raw_u.strip():
                continue
            key = raw_u.strip().lower()
            if key in seen_urls:
                continue
            seen_urls.add(key)
            url_results.append(self._analyze_single_url(
                raw_u,
                origin="user_submitted_url",
                include_reputation=include_reputation,
                evidence_out=evidence,
                reputation_out=reps,
                module_events=events,
            ))

        url_status: ModuleStatus = "not_requested"
        if url_results:
            sts = {u.module_status for u in url_results}
            url_status = "completed" if sts == {"completed"} else ("partial" if "completed" in sts else next(iter(sts)))
        rep_status: ModuleStatus = "not_requested"
        if include_reputation and url_results:
            rep_status = "unavailable" if any(r.status == "unavailable" for r in reps) else "completed"

        statuses: dict[str, ModuleStatus] = {
            "url_model": url_status,
            "message_model": msg_res.module_status if msg_res else "not_requested",
            "ocr": "completed" if ocr_origin else "not_requested",
            "reputation": rep_status,
        }
        parts = []
        if msg_res:
            parts.append(f"{msg_res.char_count} chars")
        if url_results:
            parts.append(f"{len(url_results)} URL{'s' if len(url_results) != 1 else ''}")
        prefix = "Combined OCR report" if ocr_origin else "Combined report"
        summary = f"{prefix} ({', '.join(parts)})" if parts else prefix

        return self._finalize(
            request_id=req_id,
            input_type="combined",
            safe_summary=summary,
            module_statuses=statuses,
            url_results=url_results,
            message_result=msg_res,
            ocr_result=None,
            reputation_results=reps,
            evidence=evidence,
            module_events=events,
            save_history=save_history,
            device_key=device_key,
        )
