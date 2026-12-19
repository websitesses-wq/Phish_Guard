"""SHAP TreeExplainer attribution for CatBoost/XGBoost URL classifiers."""

from __future__ import annotations

import threading
from typing import Any

import numpy as np

from ..features.url_features import FEATURE_DESCRIPTIONS, FEATURE_NAMES, feature_vector
from ..schemas.contracts import ShapFeatureItem


class UrlShapExplainer:
    def __init__(self, model: Any) -> None:
        self._model = model
        self._explainer = None
        self._lock = threading.Lock()
        if model is not None:
            try:
                import shap
                self._explainer = shap.TreeExplainer(model)
            except Exception:
                self._explainer = None

    @property
    def available(self) -> bool:
        return self._explainer is not None

    def explain(self, features: dict[str, float], top_k: int = 8) -> tuple[float | None, list[ShapFeatureItem]]:
        if self._explainer is None:
            return None, []
        vec = np.array([feature_vector(features)], dtype=float)
        with self._lock:
            vals = self._explainer.shap_values(vec)
            expected = self._explainer.expected_value
        if isinstance(vals, list):
            row = np.asarray(vals[1][0], dtype=float)
            base_val = float(np.asarray(expected[1]).ravel()[0])
        else:
            row = np.asarray(vals[0], dtype=float)
            base_val = float(np.asarray(expected).ravel()[0])

        indexed = sorted(
            [(FEATURE_NAMES[i], float(vec[0, i]), float(row[i])) for i in range(len(FEATURE_NAMES))],
            key=lambda x: abs(x[2]),
            reverse=True,
        )[:top_k]

        items: list[ShapFeatureItem] = []
        for fname, fval, sval in indexed:
            label, desc = FEATURE_DESCRIPTIONS.get(fname, (fname, ""))
            if abs(sval) < 0.005:
                direction = "neutral"
            elif sval > 0:
                direction = "increases_risk"
            else:
                direction = "decreases_risk"
            verb = "pushed risk upward" if direction == "increases_risk" else ("pushed risk downward" if direction == "decreases_risk" else "had minimal effect")
            value_disp = int(fval) if float(fval).is_integer() else round(fval, 3)
            items.append(
                ShapFeatureItem(
                    feature=fname,
                    label=label,
                    value=round(fval, 4),
                    shap_value=round(sval, 4),
                    direction=direction,
                    explanation=f"{label} = {value_disp} ({verb}). {desc}",
                )
            )
        return round(base_val, 4), items
