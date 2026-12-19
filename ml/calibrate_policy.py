"""Derive validation-selected risk policy thresholds and merge drift reference stats."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from sklearn.metrics import precision_score, recall_score

ROOT = Path(__file__).resolve().parents[1]
MODELS_DIR = ROOT / "Trained_Models"


def _select_thresholds(probs: np.ndarray, labels: np.ndarray, target_low_recall: float = 0.97, target_high_precision: float = 0.96) -> dict:
    """Pick conservative MEDIUM (low-cutoff) and HIGH (high-cutoff) thresholds from validation data."""
    grid = np.linspace(0.05, 0.95, 91)

    # Low -> Medium cutoff: highest threshold that still preserves >= target_low_recall on phishing/suspicious.
    medium_cutoff = 0.25
    for t in reversed(grid):
        preds = (probs >= t).astype(int)
        if recall_score(labels, preds, zero_division=0) >= target_low_recall:
            medium_cutoff = float(t)
            break

    # Medium -> High cutoff: lowest threshold >= medium_cutoff + 0.15 achieving >= target_high_precision.
    high_cutoff = 0.70
    for t in grid:
        if t < medium_cutoff + 0.15:
            continue
        preds = (probs >= t).astype(int)
        if precision_score(labels, preds, zero_division=0) >= target_high_precision and preds.sum() > 0:
            high_cutoff = float(t)
            break

    medium_cutoff = round(max(0.15, min(0.45, medium_cutoff)), 2)
    high_cutoff = round(max(medium_cutoff + 0.20, min(0.85, high_cutoff)), 2)

    preds_med = (probs >= medium_cutoff).astype(int)
    preds_high = (probs >= high_cutoff).astype(int)
    return {
        "medium_threshold": medium_cutoff,
        "high_threshold": high_cutoff,
        "validation_at_medium": {
            "recall": round(float(recall_score(labels, preds_med, zero_division=0)), 4),
            "precision": round(float(precision_score(labels, preds_med, zero_division=0)), 4),
        },
        "validation_at_high": {
            "recall": round(float(recall_score(labels, preds_high, zero_division=0)), 4),
            "precision": round(float(precision_score(labels, preds_high, zero_division=0)), 4),
        },
    }


def main() -> None:
    url_val_probs = np.load(MODELS_DIR / "url_catboost" / "val_probs.npy")
    url_val_labels = np.load(MODELS_DIR / "url_catboost" / "val_labels.npy")
    msg_val_probs = np.load(MODELS_DIR / "message_distilbert" / "val_probs.npy")
    msg_val_labels = np.load(MODELS_DIR / "message_distilbert" / "val_labels.npy")

    url_thresh = _select_thresholds(url_val_probs, url_val_labels, target_low_recall=0.97, target_high_precision=0.96)
    msg_thresh = _select_thresholds(msg_val_probs, msg_val_labels, target_low_recall=0.97, target_high_precision=0.96)

    policy = {
        "policy_version": "risk-policy-v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "selection_method": (
            "Validation-curve threshold selection: LOW/MEDIUM boundary targets >=97% phishing recall "
            "to reduce missed threats; MEDIUM/HIGH boundary targets >=96% precision to limit false alarms."
        ),
        "url_thresholds": url_thresh,
        "message_thresholds": msg_thresh,
        "reputation_override_rule": (
            "A confirmed 'malicious' reputation lookup escalates risk to at least HIGH while keeping "
            "the classifier probability separate. 'no_result' and 'unavailable' never lower risk."
        ),
        "combined_rule": (
            "Final category takes the highest risk category across completed modules (URL, message, "
            "reputation). Unavailable or failed modules are surfaced explicitly as partial status."
        ),
        "disclaimer": (
            "PhishGuard provides an automated, indicative assessment for awareness and decision support. "
            "It can make mistakes and cannot guarantee that a URL, message or screenshot is safe or malicious. "
            "Do not rely on it as the only security control. Verify unexpected requests through an independently "
            "obtained official contact channel."
        ),
    }
    (MODELS_DIR / "risk_policy_v1.json").write_text(json.dumps(policy, indent=2), encoding="utf-8")

    # Merge drift reference statistics
    url_ref = json.loads((MODELS_DIR / "url_catboost" / "reference_features.json").read_text(encoding="utf-8"))
    msg_ref = json.loads((MODELS_DIR / "message_distilbert" / "reference_features.json").read_text(encoding="utf-8"))
    ref_combined = {
        "reference_date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "url_features": url_ref,
        "message_features": msg_ref,
        "psi_thresholds": {"none": 0.10, "moderate": 0.20, "significant": 0.25},
    }
    (MODELS_DIR / "reference_stats.json").write_text(json.dumps(ref_combined, indent=2), encoding="utf-8")

    print("Saved risk_policy_v1.json:")
    print(f"  URL thresholds    : {url_thresh['medium_threshold']} / {url_thresh['high_threshold']}")
    print(f"  Message thresholds: {msg_thresh['medium_threshold']} / {msg_thresh['high_threshold']}")


if __name__ == "__main__":
    main()
