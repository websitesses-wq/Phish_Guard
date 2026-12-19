"""Train and evaluate URL phishing classifiers (CatBoost baseline + XGBoost alternative).

Follows the DPR baseline (CatBoost + SHAP) while also benchmarking the PPT
alternative (XGBoost), a Logistic Regression baseline, and a naive majority
baseline on identical domain-grouped splits.
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import shap
from catboost import CatBoostClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
    roc_curve,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.features.url_features import (
    FEATURE_NAMES,
    FEATURE_SCHEMA_CHECKSUM,
    SCHEMA_VERSION,
)

DATA_DIR = ROOT / "Trained_Models" / "data_prepared"
CATBOOST_DIR = ROOT / "Trained_Models" / "url_catboost"
XGB_DIR = ROOT / "Trained_Models" / "url_xgboost_baseline"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _ece(y_true: np.ndarray, probs: np.ndarray, n_bins: int = 10) -> float:
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    n = len(y_true)
    for lo, hi in zip(bins[:-1], bins[1:]):
        mask = (probs >= lo) & (probs < hi if hi < 1.0 else probs <= hi)
        if mask.any():
            ece += (mask.sum() / n) * abs(y_true[mask].mean() - probs[mask].mean())
    return float(ece)


def _bootstrap_ci(y_true: np.ndarray, y_prob: np.ndarray, metric_fn, n_boot: int = 300, seed: int = 42) -> list[float]:
    rng = np.random.default_rng(seed)
    n = len(y_true)
    scores = []
    for _ in range(n_boot):
        idx = rng.integers(0, n, size=n)
        if len(np.unique(y_true[idx])) < 2:
            continue
        scores.append(float(metric_fn(y_true[idx], y_prob[idx])))
    return [round(float(np.percentile(scores, 2.5)), 4), round(float(np.percentile(scores, 97.5)), 4)]


def _eval_binary(y_true: np.ndarray, probs: np.ndarray, threshold: float = 0.5) -> dict[str, Any]:
    preds = (probs >= threshold).astype(int)
    cm = confusion_matrix(y_true, preds, labels=[0, 1])
    tn, fp, fn, tp = cm.ravel()
    return {
        "threshold": round(float(threshold), 4),
        "precision": round(float(precision_score(y_true, preds, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, preds, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, preds, zero_division=0)), 4),
        "roc_auc": round(float(roc_auc_score(y_true, probs)), 4),
        "pr_auc": round(float(average_precision_score(y_true, probs)), 4),
        "brier_score": round(float(brier_score_loss(y_true, probs)), 4),
        "ece": round(_ece(y_true, probs), 4),
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
    }


def _plot_confusion_and_roc(y_true: np.ndarray, probs: np.ndarray, out_path: Path, title: str) -> None:
    preds = (probs >= 0.5).astype(int)
    cm = confusion_matrix(y_true, preds, labels=[0, 1])
    fig, axes = plt.subplots(1, 2, figsize=(9.5, 4.0))
    im = axes[0].imshow(cm, cmap="Greys")
    axes[0].set_xticks([0, 1], ["Legit (0)", "Phishing (1)"])
    axes[0].set_yticks([0, 1], ["Legit (0)", "Phishing (1)"])
    axes[0].set_xlabel("Predicted")
    axes[0].set_ylabel("Actual")
    axes[0].set_title(f"{title} — Confusion Matrix")
    for i in range(2):
        for j in range(2):
            val = cm[i, j]
            color = "white" if val > cm.max() * 0.55 else "#1E1E1E"
            axes[0].text(j, i, f"{val:,}", ha="center", va="center", color=color, fontsize=11, fontweight="bold")
    fig.colorbar(im, ax=axes[0], fraction=0.046, pad=0.04)

    fpr, tpr, _ = roc_curve(y_true, probs)
    auc = roc_auc_score(y_true, probs)
    axes[1].plot(fpr, tpr, color="#1E1E1E", lw=2, label=f"ROC AUC = {auc:.4f}")
    axes[1].plot([0, 1], [0, 1], color="#A0A4AC", ls="--", lw=1)
    axes[1].set_xlabel("False Positive Rate")
    axes[1].set_ylabel("True Positive Rate")
    axes[1].set_title(f"{title} — ROC Curve")
    axes[1].legend(loc="lower right")
    axes[1].grid(True, alpha=0.25)

    fig.tight_layout()
    fig.savefig(out_path, dpi=140)
    plt.close(fig)


def _compute_reference_stats(df: pd.DataFrame, probs: np.ndarray) -> dict[str, Any]:
    features_stats: dict[str, Any] = {}
    for col in FEATURE_NAMES:
        vals = df[col].astype(float).to_numpy()
        edges = np.unique(np.quantile(vals, np.linspace(0, 1, 11)))
        if len(edges) < 3:
            counts = {"0": int((vals == 0).sum()), "gt0": int((vals > 0).sum())}
            features_stats[col] = {
                "type": "binary_or_low_card",
                "mean": round(float(vals.mean()), 5),
                "std": round(float(vals.std()), 5),
                "p50": round(float(np.median(vals)), 5),
                "p95": round(float(np.quantile(vals, 0.95)), 5),
                "counts": counts,
                "n": int(len(vals)),
            }
        else:
            hist, bin_edges = np.histogram(vals, bins=edges)
            features_stats[col] = {
                "type": "continuous",
                "mean": round(float(vals.mean()), 5),
                "std": round(float(vals.std()), 5),
                "p50": round(float(np.median(vals)), 5),
                "p95": round(float(np.quantile(vals, 0.95)), 5),
                "bin_edges": [round(float(x), 5) for x in bin_edges],
                "hist_counts": [int(x) for x in hist],
                "n": int(len(vals)),
            }
    prob_hist, prob_edges = np.histogram(probs, bins=np.linspace(0, 1, 11))
    features_stats["_model_probability"] = {
        "type": "continuous",
        "mean": round(float(probs.mean()), 5),
        "std": round(float(probs.std()), 5),
        "p50": round(float(np.median(probs)), 5),
        "p95": round(float(np.quantile(probs, 0.95)), 5),
        "bin_edges": [round(float(x), 5) for x in prob_edges],
        "hist_counts": [int(x) for x in prob_hist],
        "n": int(len(probs)),
    }
    return features_stats


def main() -> None:
    CATBOOST_DIR.mkdir(parents=True, exist_ok=True)
    XGB_DIR.mkdir(parents=True, exist_ok=True)

    train_df = pd.read_csv(DATA_DIR / "urls_train.csv")
    val_df = pd.read_csv(DATA_DIR / "urls_val.csv")
    test_df = pd.read_csv(DATA_DIR / "urls_test.csv")

    feature_cols = list(FEATURE_NAMES)
    assert all(c in train_df.columns for c in feature_cols), "Feature schema mismatch!"

    X_train, y_train = train_df[feature_cols].astype(float), train_df["is_phishing"].astype(int).to_numpy()
    X_val, y_val = val_df[feature_cols].astype(float), val_df["is_phishing"].astype(int).to_numpy()
    X_test, y_test = test_df[feature_cols].astype(float), test_df["is_phishing"].astype(int).to_numpy()

    # 1. Naive majority baseline
    maj_prob = np.full(len(y_test), float(y_train.mean()))
    naive_metrics = _eval_binary(y_test, maj_prob, threshold=0.5)

    # 2. Logistic Regression linear baseline (fit scaler ONLY on train)
    lr_pipe = Pipeline([
        ("scaler", StandardScaler()),
        ("lr", LogisticRegression(max_iter=1000, random_state=42)),
    ])
    t0 = time.perf_counter()
    lr_pipe.fit(X_train, y_train)
    lr_train_s = round(time.perf_counter() - t0, 2)
    lr_probs_test = lr_pipe.predict_proba(X_test)[:, 1]
    lr_metrics = _eval_binary(y_test, lr_probs_test)
    lr_metrics["train_seconds"] = lr_train_s

    # 3. Primary DPR baseline: CatBoostClassifier
    cb_model = CatBoostClassifier(
        iterations=1200,
        learning_rate=0.05,
        depth=6,
        l2_leaf_reg=3.0,
        eval_metric="Logloss",
        random_seed=42,
        early_stopping_rounds=80,
        verbose=200,
        thread_count=-1,
    )
    t0 = time.perf_counter()
    cb_model.fit(X_train, y_train, eval_set=(X_val, y_val), use_best_model=True)
    cb_train_s = round(time.perf_counter() - t0, 2)

    cb_val_probs = cb_model.predict_proba(X_val)[:, 1]
    cb_test_probs = cb_model.predict_proba(X_test)[:, 1]
    cb_val_metrics = _eval_binary(y_val, cb_val_probs)
    cb_test_metrics = _eval_binary(y_test, cb_test_probs)
    cb_test_metrics["train_seconds"] = cb_train_s
    cb_test_metrics["best_iteration"] = int(cb_model.get_best_iteration())
    cb_test_metrics["f1_ci_95"] = _bootstrap_ci(y_test, cb_test_probs, lambda y, p: f1_score(y, (p >= 0.5).astype(int)))
    cb_test_metrics["roc_auc_ci_95"] = _bootstrap_ci(y_test, cb_test_probs, roc_auc_score)

    # Slice-based error analysis on test set
    slices = {}
    for sname, mask in [
        ("with_path", test_df["has_path"].to_numpy() == 1),
        ("root_only", test_df["has_path"].to_numpy() == 0),
        ("has_digits_or_symbols", (test_df["digit_count"].to_numpy() > 0) | (test_df["hyphen_count"].to_numpy() > 0)),
        ("long_url_ge_45", test_df["url_length"].to_numpy() >= 45),
    ]:
        if mask.sum() >= 30 and len(np.unique(y_test[mask])) == 2:
            slices[sname] = {
                "count": int(mask.sum()),
                **_eval_binary(y_test[mask], cb_test_probs[mask]),
            }
        elif mask.sum() >= 10:
            preds_s = (cb_test_probs[mask] >= 0.5).astype(int)
            slices[sname] = {
                "count": int(mask.sum()),
                "positive_rate_actual": round(float(y_test[mask].mean()), 4),
                "accuracy": round(float((preds_s == y_test[mask]).mean()), 4),
            }

    # Global SHAP importance on a sample of 1000 test URLs
    explainer = shap.TreeExplainer(cb_model)
    sample_idx = np.random.default_rng(42).choice(len(X_test), size=min(1000, len(X_test)), replace=False)
    shap_vals = explainer.shap_values(X_test.iloc[sample_idx])
    if isinstance(shap_vals, list):
        shap_vals = shap_vals[1]
    mean_abs_shap = np.abs(shap_vals).mean(axis=0)
    top_features = sorted(
        [{"feature": col, "mean_abs_shap": round(float(val), 4)} for col, val in zip(feature_cols, mean_abs_shap)],
        key=lambda x: x["mean_abs_shap"],
        reverse=True,
    )

    # Save CatBoost artifact + validation predictions + plots
    cb_path = CATBOOST_DIR / "model.cbm"
    cb_model.save_model(str(cb_path))
    np.save(CATBOOST_DIR / "val_probs.npy", cb_val_probs)
    np.save(CATBOOST_DIR / "val_labels.npy", y_val)
    _plot_confusion_and_roc(y_test, cb_test_probs, CATBOOST_DIR / "evaluation.png", "CatBoost URL")

    # Feature importance bar plot
    top12 = top_features[:12][::-1]
    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    ax.barh([x["feature"] for x in top12], [x["mean_abs_shap"] for x in top12], color="#1E1E1E")
    ax.set_xlabel("Mean |SHAP value|")
    ax.set_title("CatBoost URL Model — Top 12 Features (SHAP)")
    ax.grid(axis="x", alpha=0.25)
    fig.tight_layout()
    fig.savefig(CATBOOST_DIR / "shap_importance.png", dpi=140)
    plt.close(fig)

    # 4. PPT alternative comparison: XGBoost
    xgb_model = XGBClassifier(
        n_estimators=1200,
        learning_rate=0.05,
        max_depth=6,
        subsample=0.85,
        colsample_bytree=0.85,
        eval_metric="logloss",
        early_stopping_rounds=80,
        random_state=42,
        n_jobs=-1,
        tree_method="hist",
    )
    t0 = time.perf_counter()
    xgb_model.fit(X_train, y_train, eval_set=[(X_val, y_val)], verbose=200)
    xgb_train_s = round(time.perf_counter() - t0, 2)

    xgb_val_probs = xgb_model.predict_proba(X_val)[:, 1]
    xgb_test_probs = xgb_model.predict_proba(X_test)[:, 1]
    xgb_test_metrics = _eval_binary(y_test, xgb_test_probs)
    xgb_test_metrics["train_seconds"] = xgb_train_s
    xgb_test_metrics["best_iteration"] = int(xgb_model.best_iteration)

    xgb_path = XGB_DIR / "model.json"
    xgb_model.save_model(str(xgb_path))
    _plot_confusion_and_roc(y_test, xgb_test_probs, XGB_DIR / "evaluation.png", "XGBoost URL")

    # Save Logistic Regression baseline inside XGB comparison dir
    joblib.dump(lr_pipe, XGB_DIR / "logreg_baseline.joblib")

    # Save reference statistics from training features for drift monitoring
    ref_stats = _compute_reference_stats(train_df, cb_val_probs)
    (CATBOOST_DIR / "reference_features.json").write_text(json.dumps(ref_stats, indent=2), encoding="utf-8")

    cb_meta = {
        "model_id": "catboost-url-v1",
        "task": "url_phishing_classification",
        "algorithm": "CatBoostClassifier",
        "schema_version": SCHEMA_VERSION,
        "schema_checksum": FEATURE_SCHEMA_CHECKSUM,
        "feature_names": feature_cols,
        "artifact_file": "model.cbm",
        "artifact_sha256": _sha256_file(cb_path),
        "artifact_bytes": cb_path.stat().st_size,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "validation_metrics": cb_val_metrics,
        "test_metrics": cb_test_metrics,
        "slice_metrics": slices,
        "top_shap_features": top_features[:15],
        "baselines_comparison": {
            "naive_majority": naive_metrics,
            "logistic_regression": lr_metrics,
            "xgboost_ppt_alternative": xgb_test_metrics,
            "catboost_dpr_baseline": cb_test_metrics,
        },
        "calibration_note": (
            "Tree boosting logloss optimization produces naturally calibrated probabilities; "
            "Brier score and ECE are measured on held-out test data."
        ),
    }
    (CATBOOST_DIR / "metadata.json").write_text(json.dumps(cb_meta, indent=2), encoding="utf-8")

    xgb_meta = {
        "model_id": "xgboost-url-v1",
        "task": "url_phishing_classification",
        "algorithm": "XGBClassifier",
        "schema_version": SCHEMA_VERSION,
        "schema_checksum": FEATURE_SCHEMA_CHECKSUM,
        "artifact_file": "model.json",
        "artifact_sha256": _sha256_file(xgb_path),
        "artifact_bytes": xgb_path.stat().st_size,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "test_metrics": xgb_test_metrics,
    }
    (XGB_DIR / "metadata.json").write_text(json.dumps(xgb_meta, indent=2), encoding="utf-8")

    print("\n=== URL Model Comparison (Held-out Test Set) ===")
    print(f"Majority baseline : F1={naive_metrics['f1']}, AUC={naive_metrics['roc_auc']}")
    print(f"LogisticReg       : F1={lr_metrics['f1']}, P={lr_metrics['precision']}, R={lr_metrics['recall']}, AUC={lr_metrics['roc_auc']}")
    print(f"XGBoost (alt)     : F1={xgb_test_metrics['f1']}, P={xgb_test_metrics['precision']}, R={xgb_test_metrics['recall']}, AUC={xgb_test_metrics['roc_auc']}, Brier={xgb_test_metrics['brier_score']}")
    print(f"CatBoost (primary): F1={cb_test_metrics['f1']}, P={cb_test_metrics['precision']}, R={cb_test_metrics['recall']}, AUC={cb_test_metrics['roc_auc']}, Brier={cb_test_metrics['brier_score']}, ECE={cb_test_metrics['ece']}")
    print(f"Top 5 SHAP features: {[f['feature'] for f in top_features[:5]]}")


if __name__ == "__main__":
    main()
