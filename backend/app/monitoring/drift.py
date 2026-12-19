"""Feature-distribution drift monitoring (PSI) kept separate from performance loss.

Never claims accuracy degradation when verified ground-truth labels are absent.
Never triggers automatic retraining.
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np


def _psi_from_reference_hist(ref_spec: dict[str, Any], current_vals: list[float]) -> float | None:
    if len(current_vals) < 10:
        return None
    eps = 1e-4
    arr = np.asarray(current_vals, dtype=float)
    if ref_spec.get("type") == "continuous" and "bin_edges" in ref_spec and "hist_counts" in ref_spec:
        edges = np.asarray(ref_spec["bin_edges"], dtype=float)
        ref_counts = np.asarray(ref_spec["hist_counts"], dtype=float)
        if len(edges) < 2 or ref_counts.sum() <= 0:
            return None
        # Extend outer edges to catch shifted out-of-range observations.
        extended_edges = edges.copy()
        extended_edges[0] = min(extended_edges[0], float(arr.min()) - 1e-6)
        extended_edges[-1] = max(extended_edges[-1], float(arr.max()) + 1e-6)
        cur_counts, _ = np.histogram(arr, bins=extended_edges)
        ref_p = np.clip(ref_counts / ref_counts.sum(), eps, 1.0)
        cur_p = np.clip(cur_counts / max(cur_counts.sum(), 1), eps, 1.0)
        psi = float(np.sum((cur_p - ref_p) * np.log(cur_p / ref_p)))
        return round(psi, 4)
    elif ref_spec.get("type") == "binary_or_low_card":
        counts = ref_spec.get("counts", {})
        ref_0 = float(counts.get("0", 0))
        ref_1 = float(counts.get("gt0", 0))
        total_ref = ref_0 + ref_1
        if total_ref <= 0:
            return None
        cur_0 = float((arr == 0).sum())
        cur_1 = float((arr > 0).sum())
        ref_p = np.clip(np.array([ref_0, ref_1]) / total_ref, eps, 1.0)
        cur_p = np.clip(np.array([cur_0, cur_1]) / max(len(arr), 1), eps, 1.0)
        return round(float(np.sum((cur_p - ref_p) * np.log(cur_p / ref_p))), 4)
    return None


def _psi_status(psi: float | None, thresholds: dict[str, float]) -> str:
    if psi is None:
        return "insufficient_samples"
    if psi >= thresholds.get("significant", 0.25):
        return "significant_drift"
    if psi >= thresholds.get("moderate", 0.20):
        return "moderate_drift"
    if psi >= thresholds.get("none", 0.10):
        return "mild_shift"
    return "stable"


class DriftMonitor:
    def __init__(self, reference_path: Path) -> None:
        self.reference_path = reference_path
        self.reference: dict[str, Any] = {}
        self._load()

    def _load(self) -> None:
        if self.reference_path.exists():
            self.reference = json.loads(self.reference_path.read_text(encoding="utf-8"))

    def compute_summary(
        self,
        url_samples: dict[str, list[float]],
        msg_samples: dict[str, list[float]],
        has_simulated: bool = False,
    ) -> dict[str, Any]:
        if not self.reference:
            return {
                "status": "reference_missing",
                "reference_date": None,
                "current_date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                "labels_available": False,
                "performance_degradation_measured": None,
                "automatic_retraining": False,
                "review_alert": False,
                "feature_groups": [],
                "message": "Reference training statistics not found yet.",
            }

        thresholds = self.reference.get("psi_thresholds", {"none": 0.10, "moderate": 0.20, "significant": 0.25})
        url_ref = self.reference.get("url_features", {})
        msg_ref = self.reference.get("message_features", {})

        watched_url = ["url_length", "hostname_length", "special_char_ratio", "digit_ratio", "hostname_entropy", "subdomain_count", "_model_probability"]
        watched_msg = ["char_length", "_model_probability"]

        feature_reports: list[dict[str, Any]] = []
        any_significant = False
        any_moderate = False
        total_url_n = max((len(v) for v in url_samples.values()), default=0)
        total_msg_n = max((len(v) for v in msg_samples.values()), default=0)

        for fname in watched_url:
            if fname not in url_ref:
                continue
            vals = url_samples.get(fname, [])
            psi = _psi_from_reference_hist(url_ref[fname], vals)
            st = _psi_status(psi, thresholds)
            if st == "significant_drift":
                any_significant = True
            elif st == "moderate_drift":
                any_moderate = True
            cur_mean = round(float(np.mean(vals)), 4) if vals else None
            feature_reports.append({
                "modality": "url",
                "feature": fname,
                "sample_count": len(vals),
                "reference_mean": url_ref[fname].get("mean"),
                "current_mean": cur_mean,
                "psi": psi,
                "status": st,
            })

        for fname in watched_msg:
            if fname not in msg_ref:
                continue
            vals = msg_samples.get(fname, [])
            psi = _psi_from_reference_hist(msg_ref[fname], vals)
            st = _psi_status(psi, thresholds)
            if st == "significant_drift":
                any_significant = True
            elif st == "moderate_drift":
                any_moderate = True
            cur_mean = round(float(np.mean(vals)), 4) if vals else None
            feature_reports.append({
                "modality": "message",
                "feature": fname,
                "sample_count": len(vals),
                "reference_mean": msg_ref[fname].get("mean"),
                "current_mean": cur_mean,
                "psi": psi,
                "status": st,
            })

        if any_significant:
            overall = "drift_alert"
        elif any_moderate:
            overall = "watch"
        elif total_url_n < 10 and total_msg_n < 10:
            overall = "collecting_baseline"
        else:
            overall = "stable"

        return {
            "status": overall,
            "reference_date": self.reference.get("reference_date"),
            "current_date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "url_sample_count": total_url_n,
            "message_sample_count": total_msg_n,
            "labels_available": False,
            "performance_degradation_measured": None,
            "performance_note": (
                "Verified ground-truth labels are not available for live submissions. "
                "Data drift alerts indicate distribution shift for human review and do not measure accuracy loss."
            ),
            "automatic_retraining": False,
            "review_alert": any_significant or any_moderate,
            "includes_simulated_shift": has_simulated,
            "psi_thresholds": thresholds,
            "feature_groups": feature_reports,
        }
