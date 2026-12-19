"""Model adapter interfaces decoupling API/UI from specific estimators."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from ..config import settings
from ..features.url_features import FEATURE_NAMES, FEATURE_SCHEMA_CHECKSUM, SCHEMA_VERSION, feature_vector


class URLModelAdapter(Protocol):
    model_id: str
    available: bool
    metadata: dict[str, Any]

    def predict_proba(self, features: dict[str, float]) -> float: ...
    def raw_model(self) -> Any: ...


class MessageModelAdapter(Protocol):
    model_id: str
    available: bool
    metadata: dict[str, Any]

    def predict_proba(self, text: str) -> float: ...


class CatBoostURLAdapter:
    def __init__(self, artifact_dir: Path) -> None:
        self.artifact_dir = artifact_dir
        self.model_id = "catboost-url-v1"
        self.available = False
        self.metadata: dict[str, Any] = {}
        self._model = None
        self._load_error: str | None = None
        self._load()

    def _load(self) -> None:
        meta_path = self.artifact_dir / "metadata.json"
        model_path = self.artifact_dir / "model.cbm"
        if not meta_path.exists() or not model_path.exists():
            self._load_error = "URL model artifact not found."
            return
        try:
            from catboost import CatBoostClassifier

            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if meta.get("schema_checksum") != FEATURE_SCHEMA_CHECKSUM:
                self._load_error = "URL feature schema checksum mismatch."
                return
            model = CatBoostClassifier()
            model.load_model(str(model_path))
            self._model = model
            self.metadata = meta
            self.model_id = meta.get("model_id", self.model_id)
            self.available = True
        except Exception as exc:  # pragma: no cover - defensive load guard
            self._load_error = f"Failed to load CatBoost model: {type(exc).__name__}"

    def predict_proba(self, features: dict[str, float]) -> float:
        if not self.available or self._model is None:
            raise RuntimeError(self._load_error or "URL model is unavailable.")
        vec = np.array([feature_vector(features)], dtype=float)
        prob = float(self._model.predict_proba(vec)[0, 1])
        return prob

    def raw_model(self) -> Any:
        return self._model


class XGBoostURLAdapter:
    """Alternative URL model adapter (matching presentation-stage XGBoost option)."""

    def __init__(self, artifact_dir: Path) -> None:
        self.artifact_dir = artifact_dir
        self.model_id = "xgboost-url-v1"
        self.available = False
        self.metadata: dict[str, Any] = {}
        self._model = None
        self._load_error: str | None = None
        self._load()

    def _load(self) -> None:
        meta_path = self.artifact_dir / "metadata.json"
        model_path = self.artifact_dir / "model.json"
        if not meta_path.exists() or not model_path.exists():
            self._load_error = "XGBoost URL model artifact not found."
            return
        try:
            from xgboost import XGBClassifier

            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if meta.get("schema_checksum") != FEATURE_SCHEMA_CHECKSUM:
                self._load_error = "URL feature schema checksum mismatch."
                return
            model = XGBClassifier()
            model.load_model(str(model_path))
            self._model = model
            self.metadata = meta
            self.model_id = meta.get("model_id", self.model_id)
            self.available = True
        except Exception as exc:
            self._load_error = f"Failed to load XGBoost model: {type(exc).__name__}"

    def predict_proba(self, features: dict[str, float]) -> float:
        if not self.available or self._model is None:
            raise RuntimeError(self._load_error or "XGBoost URL model is unavailable.")
        vec = np.array([feature_vector(features)], dtype=float)
        return float(self._model.predict_proba(vec)[0, 1])

    def raw_model(self) -> Any:
        return self._model


class DistilBERTMessageAdapter:
    def __init__(self, artifact_dir: Path) -> None:
        self.artifact_dir = artifact_dir
        self.model_id = "distilbert-msg-v1"
        self.available = False
        self.metadata: dict[str, Any] = {}
        self.temperature: float = 1.0
        self.max_length: int = 256
        self.tokenizer = None
        self.model = None
        self.device = None
        self._lock = threading.Lock()
        self._load_error: str | None = None
        self._load()

    def _load(self) -> None:
        meta_path = self.artifact_dir / "metadata.json"
        model_dir = self.artifact_dir / "model"
        if not meta_path.exists() or not model_dir.exists():
            self._load_error = "DistilBERT message model artifact not found."
            return
        try:
            import torch
            from transformers import AutoModelForSequenceClassification, AutoTokenizer

            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
            tokenizer = AutoTokenizer.from_pretrained(str(model_dir), local_files_only=True)
            model = AutoModelForSequenceClassification.from_pretrained(str(model_dir), local_files_only=True).to(device)
            model.eval()

            self.tokenizer = tokenizer
            self.model = model
            self.device = device
            self.temperature = float(meta.get("temperature_scaling", 1.0))
            self.max_length = int(meta.get("max_length", 256))
            self.model_id = meta.get("model_id", self.model_id)
            self.metadata = meta
            self.available = True
        except Exception as exc:
            self._load_error = f"Failed to load DistilBERT model: {type(exc).__name__}"

    def predict_proba(self, text: str) -> float:
        if not self.available or self.model is None or self.tokenizer is None:
            raise RuntimeError(self._load_error or "Message model is unavailable.")
        import torch

        with self._lock, torch.no_grad():
            enc = self.tokenizer(
                text,
                truncation=True,
                padding=True,
                max_length=self.max_length,
                return_tensors="pt",
            )
            enc = {k: v.to(self.device) for k, v in enc.items()}
            logits = self.model(**enc).logits
            scaled = logits / max(self.temperature, 1e-4)
            probs = torch.softmax(scaled, dim=-1)[0, 1].item()
            return float(probs)


def load_url_adapter() -> URLModelAdapter:
    if settings.url_model_variant == "xgboost":
        return XGBoostURLAdapter(settings.models_dir / "url_xgboost_baseline")
    return CatBoostURLAdapter(settings.models_dir / "url_catboost")


def load_message_adapter() -> MessageModelAdapter:
    return DistilBERTMessageAdapter(settings.models_dir / "message_distilbert")


def load_risk_policy() -> dict[str, Any]:
    path = settings.models_dir / "risk_policy_v1.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    # Conservative fallback only if policy artifact is missing.
    return {
        "policy_version": "risk-policy-fallback",
        "url_thresholds": {"medium_threshold": 0.30, "high_threshold": 0.70},
        "message_thresholds": {"medium_threshold": 0.30, "high_threshold": 0.70},
        "disclaimer": (
            "PhishGuard provides an automated, indicative assessment for awareness and decision support. "
            "It can make mistakes and cannot guarantee that a URL, message or screenshot is safe or malicious. "
            "Do not rely on it as the only security control. Verify unexpected requests through an independently "
            "obtained official contact channel."
        ),
    }


def url_schema_info() -> dict[str, str]:
    return {"schema_version": SCHEMA_VERSION, "schema_checksum": FEATURE_SCHEMA_CHECKSUM, "feature_count": str(len(FEATURE_NAMES))}
