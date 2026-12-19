"""Fine-tune DistilBERT for 10 epochs on the deduplicated email/SMS message dataset.

Also trains a TF-IDF + Logistic Regression baseline for comparison, runs
temperature-scaling probability calibration on validation logits, evaluates
once on the held-out test set (overall + email/SMS slices + bootstrap CIs),
and saves versioned artifacts + epoch logs + plots into Trained_Models/.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import random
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
import torch
from scipy.optimize import minimize_scalar
from sklearn.feature_extraction.text import TfidfVectorizer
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
from torch.utils.data import DataLoader, Dataset
from transformers import (
    AutoModelForSequenceClassification,
    AutoTokenizer,
    get_linear_schedule_with_warmup,
)

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "Trained_Models" / "data_prepared"
DISTILBERT_DIR = ROOT / "Trained_Models" / "message_distilbert"
TFIDF_DIR = ROOT / "Trained_Models" / "message_tfidf_baseline"

BASE_MODEL = "distilbert-base-uncased"
NUM_EPOCHS = 10
MAX_LENGTH = 256
BATCH_SIZE = 32
LEARNING_RATE = 2e-5
WEIGHT_DECAY = 0.01
SEED = 42


def _seed_everything(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class MessageDataset(Dataset):
    def __init__(self, texts: list[str], labels: list[int], tokenizer, max_length: int) -> None:
        self.encodings = tokenizer(
            texts,
            truncation=True,
            padding="max_length",
            max_length=max_length,
            return_tensors="pt",
        )
        self.labels = torch.tensor(labels, dtype=torch.long)

    def __len__(self) -> int:
        return len(self.labels)

    def __getitem__(self, idx: int) -> dict[str, torch.Tensor]:
        return {
            "input_ids": self.encodings["input_ids"][idx],
            "attention_mask": self.encodings["attention_mask"][idx],
            "labels": self.labels[idx],
        }


def _softmax_pos(logits: np.ndarray, temperature: float = 1.0) -> np.ndarray:
    scaled = logits / max(temperature, 1e-4)
    shifted = scaled - scaled.max(axis=1, keepdims=True)
    exps = np.exp(shifted)
    return exps[:, 1] / exps.sum(axis=1)


def _fit_temperature(val_logits: np.ndarray, val_labels: np.ndarray) -> float:
    def nll(temp: float) -> float:
        p = np.clip(_softmax_pos(val_logits, temp), 1e-7, 1 - 1e-7)
        return -float(np.mean(val_labels * np.log(p) + (1 - val_labels) * np.log(1 - p)))

    res = minimize_scalar(nll, bounds=(0.3, 5.0), method="bounded")
    return round(float(res.x), 4)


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


def _eval_probs(y_true: np.ndarray, probs: np.ndarray, threshold: float = 0.5) -> dict[str, Any]:
    preds = (probs >= threshold).astype(int)
    cm = confusion_matrix(y_true, preds, labels=[0, 1])
    tn, fp, fn, tp = cm.ravel()
    return {
        "threshold": round(float(threshold), 4),
        "accuracy": round(float((preds == y_true).mean()), 4),
        "precision": round(float(precision_score(y_true, preds, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, preds, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, preds, zero_division=0)), 4),
        "roc_auc": round(float(roc_auc_score(y_true, probs)), 4) if len(np.unique(y_true)) == 2 else None,
        "pr_auc": round(float(average_precision_score(y_true, probs)), 4) if len(np.unique(y_true)) == 2 else None,
        "brier_score": round(float(brier_score_loss(y_true, probs)), 4),
        "ece": round(_ece(y_true, probs), 4),
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
    }


@torch.no_grad()
def _predict_logits(model, loader: DataLoader, device: torch.device, use_amp: bool) -> tuple[np.ndarray, np.ndarray, float]:
    model.eval()
    all_logits = []
    all_labels = []
    total_loss = 0.0
    for batch in loader:
        input_ids = batch["input_ids"].to(device, non_blocking=True)
        attention_mask = batch["attention_mask"].to(device, non_blocking=True)
        labels = batch["labels"].to(device, non_blocking=True)
        with torch.amp.autocast("cuda", enabled=use_amp):
            out = model(input_ids=input_ids, attention_mask=attention_mask, labels=labels)
        total_loss += float(out.loss.item()) * len(labels)
        all_logits.append(out.logits.detach().float().cpu().numpy())
        all_labels.append(labels.detach().cpu().numpy())
    logits = np.concatenate(all_logits, axis=0)
    labels_arr = np.concatenate(all_labels, axis=0)
    avg_loss = total_loss / max(len(labels_arr), 1)
    return logits, labels_arr, avg_loss


def _plot_training_curves(history: list[dict[str, Any]], out_path: Path) -> None:
    epochs = [h["epoch"] for h in history]
    fig, axes = plt.subplots(1, 2, figsize=(10.0, 4.0))
    axes[0].plot(epochs, [h["train_loss"] for h in history], marker="o", color="#1E1E1E", label="Train Loss")
    axes[0].plot(epochs, [h["val_loss"] for h in history], marker="s", color="#BD4A4A", label="Val Loss")
    axes[0].set_xticks(epochs)
    axes[0].set_xlabel("Epoch")
    axes[0].set_ylabel("Cross-Entropy Loss")
    axes[0].set_title("DistilBERT 10-Epoch Loss Curve")
    axes[0].legend()
    axes[0].grid(True, alpha=0.25)

    axes[1].plot(epochs, [h["val_f1"] for h in history], marker="o", color="#1E1E1E", label="Val F1")
    axes[1].plot(epochs, [h["val_recall"] for h in history], marker="^", color="#2F895B", label="Val Recall")
    axes[1].plot(epochs, [h["val_precision"] for h in history], marker="s", color="#477BC6", label="Val Precision")
    axes[1].set_xticks(epochs)
    axes[1].set_ylim(0.85, 1.01)
    axes[1].set_xlabel("Epoch")
    axes[1].set_ylabel("Score")
    axes[1].set_title("DistilBERT Validation Metrics (10 Epochs)")
    axes[1].legend(loc="lower right")
    axes[1].grid(True, alpha=0.25)

    fig.tight_layout()
    fig.savefig(out_path, dpi=140)
    plt.close(fig)


def _plot_confusion_and_roc(y_true: np.ndarray, probs: np.ndarray, out_path: Path) -> None:
    preds = (probs >= 0.5).astype(int)
    cm = confusion_matrix(y_true, preds, labels=[0, 1])
    fig, axes = plt.subplots(1, 2, figsize=(9.5, 4.0))
    im = axes[0].imshow(cm, cmap="Greys")
    axes[0].set_xticks([0, 1], ["Legit (0)", "Suspicious (1)"])
    axes[0].set_yticks([0, 1], ["Legit (0)", "Suspicious (1)"])
    axes[0].set_xlabel("Predicted")
    axes[0].set_ylabel("Actual")
    axes[0].set_title("DistilBERT Message — Confusion Matrix")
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
    axes[1].set_title("DistilBERT Message — ROC Curve")
    axes[1].legend(loc="lower right")
    axes[1].grid(True, alpha=0.25)

    fig.tight_layout()
    fig.savefig(out_path, dpi=140)
    plt.close(fig)


def main() -> None:
    _seed_everything(SEED)
    DISTILBERT_DIR.mkdir(parents=True, exist_ok=True)
    TFIDF_DIR.mkdir(parents=True, exist_ok=True)
    best_model_dir = DISTILBERT_DIR / "model"
    best_model_dir.mkdir(parents=True, exist_ok=True)

    train_df = pd.read_csv(DATA_DIR / "messages_train.csv")
    val_df = pd.read_csv(DATA_DIR / "messages_val.csv")
    test_df = pd.read_csv(DATA_DIR / "messages_test.csv")

    train_texts = train_df["text"].astype(str).tolist()
    val_texts = val_df["text"].astype(str).tolist()
    test_texts = test_df["text"].astype(str).tolist()
    y_train = train_df["label"].astype(int).to_numpy()
    y_val = val_df["label"].astype(int).to_numpy()
    y_test = test_df["label"].astype(int).to_numpy()

    # 1. Baseline: TF-IDF + Logistic Regression (fit strictly on training set)
    print("Training TF-IDF + LogisticRegression baseline...")
    tfidf_pipe = Pipeline([
        ("tfidf", TfidfVectorizer(max_features=20000, ngram_range=(1, 2), sublinear_tf=True)),
        ("clf", LogisticRegression(max_iter=1000, class_weight="balanced", random_state=SEED)),
    ])
    t0 = time.perf_counter()
    tfidf_pipe.fit(train_texts, y_train)
    tfidf_train_s = round(time.perf_counter() - t0, 2)
    tfidf_probs_test = tfidf_pipe.predict_proba(test_texts)[:, 1]
    tfidf_metrics = _eval_probs(y_test, tfidf_probs_test)
    tfidf_metrics["train_seconds"] = tfidf_train_s
    joblib.dump(tfidf_pipe, TFIDF_DIR / "tfidf_logreg.joblib")
    (TFIDF_DIR / "metadata.json").write_text(json.dumps({
        "model_id": "tfidf-logreg-msg-v1",
        "test_metrics": tfidf_metrics,
        "trained_at": datetime.now(timezone.utc).isoformat(),
    }, indent=2), encoding="utf-8")

    # Majority baseline
    maj_prob = np.full(len(y_test), float(y_train.mean()))
    naive_metrics = _eval_probs(y_test, maj_prob, threshold=0.5)

    # 2. Fine-tune DistilBERT for EXACTLY 10 epochs
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    use_amp = device.type == "cuda"
    print(f"Fine-tuning {BASE_MODEL} for {NUM_EPOCHS} epochs on device={device} (amp={use_amp})...")

    tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL)
    train_ds = MessageDataset(train_texts, y_train.tolist(), tokenizer, MAX_LENGTH)
    val_ds = MessageDataset(val_texts, y_val.tolist(), tokenizer, MAX_LENGTH)
    test_ds = MessageDataset(test_texts, y_test.tolist(), tokenizer, MAX_LENGTH)

    train_loader = DataLoader(train_ds, batch_size=BATCH_SIZE, shuffle=True, pin_memory=use_amp)
    val_loader = DataLoader(val_ds, batch_size=BATCH_SIZE * 2, shuffle=False, pin_memory=use_amp)
    test_loader = DataLoader(test_ds, batch_size=BATCH_SIZE * 2, shuffle=False, pin_memory=use_amp)

    model = AutoModelForSequenceClassification.from_pretrained(
        BASE_MODEL,
        num_labels=2,
        id2label={0: "legitimate", 1: "suspicious"},
        label2id={"legitimate": 0, "suspicious": 1},
    ).to(device)

    # Mild class-weighted cross-entropy to respect class imbalance (spam is ~19%)
    counts = np.bincount(y_train, minlength=2)
    weights = torch.tensor([len(y_train) / (2.0 * max(counts[0], 1)), len(y_train) / (2.0 * max(counts[1], 1))], dtype=torch.float32, device=device)
    criterion = torch.nn.CrossEntropyLoss(weight=weights)

    optimizer = torch.optim.AdamW(model.parameters(), lr=LEARNING_RATE, weight_decay=WEIGHT_DECAY)
    total_steps = len(train_loader) * NUM_EPOCHS
    warmup_steps = int(0.1 * total_steps)
    scheduler = get_linear_schedule_with_warmup(optimizer, num_warmup_steps=warmup_steps, num_training_steps=total_steps)
    scaler = torch.amp.GradScaler("cuda", enabled=use_amp)

    epoch_history: list[dict[str, Any]] = []
    best_val_f1 = -1.0
    best_val_loss = float("inf")
    best_epoch = 0

    t_start_all = time.perf_counter()
    for epoch in range(1, NUM_EPOCHS + 1):
        t_ep = time.perf_counter()
        model.train()
        running_loss = 0.0
        n_seen = 0
        for batch in train_loader:
            optimizer.zero_grad(set_to_none=True)
            input_ids = batch["input_ids"].to(device, non_blocking=True)
            attention_mask = batch["attention_mask"].to(device, non_blocking=True)
            labels = batch["labels"].to(device, non_blocking=True)
            with torch.amp.autocast("cuda", enabled=use_amp):
                out = model(input_ids=input_ids, attention_mask=attention_mask)
                loss = criterion(out.logits, labels)
            scaler.scale(loss).backward()
            scaler.unscale_(optimizer)
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            scaler.step(optimizer)
            scaler.update()
            scheduler.step()
            running_loss += float(loss.item()) * len(labels)
            n_seen += len(labels)

        train_loss = running_loss / max(n_seen, 1)
        val_logits, val_labels_arr, val_loss = _predict_logits(model, val_loader, device, use_amp)
        val_probs = _softmax_pos(val_logits, 1.0)
        val_m = _eval_probs(val_labels_arr, val_probs, threshold=0.5)
        ep_seconds = round(time.perf_counter() - t_ep, 2)

        row = {
            "epoch": epoch,
            "train_loss": round(train_loss, 4),
            "val_loss": round(val_loss, 4),
            "val_accuracy": val_m["accuracy"],
            "val_precision": val_m["precision"],
            "val_recall": val_m["recall"],
            "val_f1": val_m["f1"],
            "val_roc_auc": val_m["roc_auc"],
            "val_pr_auc": val_m["pr_auc"],
            "epoch_seconds": ep_seconds,
        }
        epoch_history.append(row)
        print(
            f"Epoch {epoch:2d}/{NUM_EPOCHS} | train_loss={train_loss:.4f} | val_loss={val_loss:.4f} "
            f"| val_F1={val_m['f1']:.4f} | P={val_m['precision']:.4f} | R={val_m['recall']:.4f} | {ep_seconds:.1f}s"
        )

        # Save best checkpoint by val_f1 (tie-break by lower val_loss)
        if (val_m["f1"] > best_val_f1) or (math.isclose(val_m["f1"], best_val_f1, abs_tol=1e-4) and val_loss < best_val_loss):
            best_val_f1 = val_m["f1"]
            best_val_loss = val_loss
            best_epoch = epoch
            model.save_pretrained(str(best_model_dir))
            tokenizer.save_pretrained(str(best_model_dir))

    total_train_seconds = round(time.perf_counter() - t_start_all, 2)
    final_epoch_metrics = epoch_history[-1]

    # Reload best checkpoint for calibration and final test evaluation
    best_model = AutoModelForSequenceClassification.from_pretrained(str(best_model_dir)).to(device)
    val_logits, val_labels_arr, _ = _predict_logits(best_model, val_loader, device, use_amp)
    uncal_val_probs = _softmax_pos(val_logits, 1.0)
    temperature = _fit_temperature(val_logits, val_labels_arr)
    cal_val_probs = _softmax_pos(val_logits, temperature)

    uncal_val_metrics = _eval_probs(val_labels_arr, uncal_val_probs)
    cal_val_metrics = _eval_probs(val_labels_arr, cal_val_probs)

    # Single held-out test evaluation
    test_logits, test_labels_arr, _ = _predict_logits(best_model, test_loader, device, use_amp)
    test_probs_uncal = _softmax_pos(test_logits, 1.0)
    test_probs = _softmax_pos(test_logits, temperature)
    test_metrics = _eval_probs(test_labels_arr, test_probs)
    test_metrics["brier_before_calibration"] = round(float(brier_score_loss(test_labels_arr, test_probs_uncal)), 4)
    test_metrics["ece_before_calibration"] = round(_ece(test_labels_arr, test_probs_uncal), 4)
    test_metrics["f1_ci_95"] = _bootstrap_ci(test_labels_arr, test_probs, lambda y, p: f1_score(y, (p >= 0.5).astype(int)))
    test_metrics["roc_auc_ci_95"] = _bootstrap_ci(test_labels_arr, test_probs, roc_auc_score)

    # Slice-based error analysis: email vs sms
    slice_metrics: dict[str, Any] = {}
    for src in ("email", "sms"):
        mask = (test_df["source_type"] == src).to_numpy()
        if mask.sum() > 0:
            slice_metrics[src] = {
                "count": int(mask.sum()),
                **_eval_probs(test_labels_arr[mask], test_probs[mask]),
            }

    # Separate synthetic 10-row sanity check
    syn_path = DATA_DIR / "messages_synthetic_check.csv"
    syn_metrics = None
    if syn_path.exists():
        syn_df = pd.read_csv(syn_path)
        syn_ds = MessageDataset(syn_df["text"].astype(str).tolist(), syn_df["label"].astype(int).tolist(), tokenizer, MAX_LENGTH)
        syn_loader = DataLoader(syn_ds, batch_size=16, shuffle=False)
        syn_logits, syn_labels_arr, _ = _predict_logits(best_model, syn_loader, device, use_amp)
        syn_probs = _softmax_pos(syn_logits, temperature)
        syn_metrics = {
            "count": int(len(syn_df)),
            "note": "Isolated repeated synthetic CSV (10 unique sentences), excluded from main test metrics.",
            **_eval_probs(syn_labels_arr, syn_probs),
        }

    # Save calibration outputs, epoch history, reference stats, and plots
    np.save(DISTILBERT_DIR / "val_probs.npy", cal_val_probs)
    np.save(DISTILBERT_DIR / "val_labels.npy", val_labels_arr)
    (DISTILBERT_DIR / "epoch_history.json").write_text(json.dumps(epoch_history, indent=2), encoding="utf-8")
    _plot_training_curves(epoch_history, DISTILBERT_DIR / "training_curves_10ep.png")
    _plot_confusion_and_roc(test_labels_arr, test_probs, DISTILBERT_DIR / "evaluation.png")

    # Save reference message stats for drift monitoring
    train_lengths = train_df["text"].astype(str).str.len().to_numpy()
    len_edges = np.unique(np.quantile(train_lengths, np.linspace(0, 1, 11)))
    len_hist, len_edges_out = np.histogram(train_lengths, bins=len_edges)
    prob_hist, prob_edges_out = np.histogram(cal_val_probs, bins=np.linspace(0, 1, 11))
    msg_ref = {
        "char_length": {
            "type": "continuous",
            "mean": round(float(train_lengths.mean()), 4),
            "std": round(float(train_lengths.std()), 4),
            "p50": round(float(np.median(train_lengths)), 4),
            "p95": round(float(np.quantile(train_lengths, 0.95)), 4),
            "bin_edges": [round(float(x), 4) for x in len_edges_out],
            "hist_counts": [int(x) for x in len_hist],
            "n": int(len(train_lengths)),
        },
        "_model_probability": {
            "type": "continuous",
            "mean": round(float(cal_val_probs.mean()), 4),
            "std": round(float(cal_val_probs.std()), 4),
            "p50": round(float(np.median(cal_val_probs)), 4),
            "p95": round(float(np.quantile(cal_val_probs, 0.95)), 4),
            "bin_edges": [round(float(x), 4) for x in prob_edges_out],
            "hist_counts": [int(x) for x in prob_hist],
            "n": int(len(cal_val_probs)),
        },
    }
    (DISTILBERT_DIR / "reference_features.json").write_text(json.dumps(msg_ref, indent=2), encoding="utf-8")

    # Compute checksum of saved weights file
    weights_file = next(
        (p for p in (best_model_dir / "model.safetensors", best_model_dir / "pytorch_model.bin") if p.exists()),
        None,
    )
    meta = {
        "model_id": "distilbert-msg-v1",
        "task": "message_suspicious_classification",
        "base_checkpoint": BASE_MODEL,
        "tokenizer_pairing": BASE_MODEL,
        "max_length": MAX_LENGTH,
        "epochs_trained": NUM_EPOCHS,
        "best_epoch_selected": best_epoch,
        "device_trained": str(device),
        "mixed_precision": use_amp,
        "batch_size": BATCH_SIZE,
        "learning_rate": LEARNING_RATE,
        "class_weighting": "inverse_frequency_balanced",
        "temperature_scaling": temperature,
        "total_train_seconds": total_train_seconds,
        "artifact_dir": "model",
        "weights_file": weights_file.name if weights_file else None,
        "weights_sha256": _sha256_file(weights_file) if weights_file else None,
        "weights_bytes": weights_file.stat().st_size if weights_file else None,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "validation_metrics_before_calibration": uncal_val_metrics,
        "validation_metrics_after_calibration": cal_val_metrics,
        "final_epoch_10_validation_metrics": final_epoch_metrics,
        "test_metrics": test_metrics,
        "slice_metrics": slice_metrics,
        "synthetic_sanity_check": syn_metrics,
        "baselines_comparison": {
            "naive_majority": naive_metrics,
            "tfidf_logistic_regression": tfidf_metrics,
            "distilbert_10ep_best_ckpt": test_metrics,
        },
        "tactic_label_note": (
            "Uploaded message datasets provide binary ham/spam labels only, not ground-truth "
            "multi-label social-engineering tactic annotations. Tactic tags in the app are therefore "
            "explicitly labeled as rule-based indicators."
        ),
        "epoch_history": epoch_history,
    }
    (DISTILBERT_DIR / "metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    print("\n=== Message Model Comparison (Held-out Test Set) ===")
    print(f"Majority baseline : F1={naive_metrics['f1']}, AUC={naive_metrics['roc_auc']}")
    print(f"TF-IDF + LogReg   : F1={tfidf_metrics['f1']}, P={tfidf_metrics['precision']}, R={tfidf_metrics['recall']}, AUC={tfidf_metrics['roc_auc']}")
    print(f"DistilBERT (best ep {best_epoch}/10, T={temperature}): F1={test_metrics['f1']}, P={test_metrics['precision']}, R={test_metrics['recall']}, AUC={test_metrics['roc_auc']}, Brier={test_metrics['brier_score']} (was {test_metrics['brier_before_calibration']})")
    print(f"Slices: email F1={slice_metrics.get('email', {}).get('f1')}, sms F1={slice_metrics.get('sms', {}).get('f1')}")


if __name__ == "__main__":
    main()
