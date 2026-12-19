"""Prepare a balanced, non-path-biased URL phishing dataset (pirocheto/phishing-url, CC BY 4.0).

Uses the exact versioned lexical/structural feature extractor from
backend/app/features/url_features.py (zero DNS/WHOIS/live network fields).
Also records a separate PhiUSIIL root-only cross-dataset evaluation caveat.
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from datasets import load_dataset
from sklearn.model_selection import GroupShuffleSplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.features.url_features import (
    FEATURE_NAMES,
    FEATURE_SCHEMA_CHECKSUM,
    SCHEMA_VERSION,
    extract_url_features,
)

OUT_DIR = ROOT / "Trained_Models" / "data_prepared"
AUDIT_PATH = ROOT / "Trained_Models" / "dataset_audit.json"
CACHE_DIR = ROOT / "Datasets" / "external_url_benchmark"

HF_DATASET = "pirocheto/phishing-url"


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    print(f"Loading {HF_DATASET} (train + test combined before domain-grouped re-split)...")
    ds_tr = load_dataset(HF_DATASET, split="train").to_pandas()[["url", "status"]]
    ds_te = load_dataset(HF_DATASET, split="test").to_pandas()[["url", "status"]]
    df = pd.concat([ds_tr, ds_te], ignore_index=True)
    raw_rows = len(df)

    df = df.dropna(subset=["url", "status"]).copy()
    df["url"] = df["url"].astype(str).str.strip()
    df["is_phishing"] = (df["status"].astype(str).str.strip().str.lower() == "phishing").astype(int)

    # Drop duplicate URLs and resolve any conflicting labels
    conflicts = df.groupby("url")["is_phishing"].nunique()
    conflict_urls = set(conflicts[conflicts > 1].index)
    df = df[~df["url"].isin(conflict_urls)].drop_duplicates(subset=["url"]).reset_index(drop=True)

    # Save raw clean snapshot for reproducibility
    df[["url", "status", "is_phishing"]].to_csv(CACHE_DIR / "pirocheto_phishing_url_clean.csv", index=False)

    # Extract versioned lexical/structural features ONLY (no DNS/WHOIS/HTML/network)
    records = []
    skipped = 0
    for row in df.itertuples(index=False):
        try:
            feats, meta = extract_url_features(row.url)
        except ValueError:
            skipped += 1
            continue
        rec = dict(feats)
        rec["is_phishing"] = int(row.is_phishing)
        rec["group_domain"] = meta["registrable_domain"] or meta["hostname"]
        rec["url_hash"] = hashlib.sha256(row.url.encode("utf-8")).hexdigest()[:12]
        rec["has_path"] = int(len(meta["path"].strip("/")) > 0)
        records.append(rec)

    feat_df = pd.DataFrame(records)
    print(f"Extracted {len(feat_df)} URL rows (skipped {skipped} malformed, {len(conflict_urls)} conflicts)")

    path_crosstab = pd.crosstab(feat_df["is_phishing"], feat_df["has_path"], normalize="index").round(4)
    print("Path presence ratio by class (0=legit, 1=phishing):")
    print(path_crosstab)

    # Domain-grouped split so identical registrable domains never cross train/val/test.
    gss1 = GroupShuffleSplit(n_splits=1, test_size=0.30, random_state=42)
    train_idx, temp_idx = next(gss1.split(feat_df, feat_df["is_phishing"], groups=feat_df["group_domain"]))
    train_df = feat_df.iloc[train_idx].reset_index(drop=True)
    temp_df = feat_df.iloc[temp_idx].reset_index(drop=True)

    gss2 = GroupShuffleSplit(n_splits=1, test_size=0.50, random_state=42)
    val_idx, test_idx = next(gss2.split(temp_df, temp_df["is_phishing"], groups=temp_df["group_domain"]))
    val_df = temp_df.iloc[val_idx].reset_index(drop=True)
    test_df = temp_df.iloc[test_idx].reset_index(drop=True)

    assert set(train_df["group_domain"]).isdisjoint(set(val_df["group_domain"]))
    assert set(train_df["group_domain"]).isdisjoint(set(test_df["group_domain"]))
    assert set(val_df["group_domain"]).isdisjoint(set(test_df["group_domain"]))

    keep_cols = list(FEATURE_NAMES) + ["is_phishing", "group_domain", "url_hash", "has_path"]
    train_df[keep_cols].to_csv(OUT_DIR / "urls_train.csv", index=False)
    val_df[keep_cols].to_csv(OUT_DIR / "urls_val.csv", index=False)
    test_df[keep_cols].to_csv(OUT_DIR / "urls_test.csv", index=False)

    url_audit = {
        "source": f"Hugging Face {HF_DATASET} (real legitimate & phishing URLs with deep paths)",
        "license": "CC BY 4.0",
        "local_file": str((CACHE_DIR / "pirocheto_phishing_url_clean.csv").relative_to(ROOT)),
        "raw_rows": int(raw_rows),
        "unique_urls_available": int(len(df)),
        "usable_rows": int(len(feat_df)),
        "skipped_malformed": int(skipped),
        "conflicts_dropped": int(len(conflict_urls)),
        "feature_schema_version": SCHEMA_VERSION,
        "feature_schema_checksum": FEATURE_SCHEMA_CHECKSUM,
        "feature_count": len(FEATURE_NAMES),
        "label_mapping": "phishing -> 1; legitimate -> 0",
        "split_method": "GroupShuffleSplit by registrable_domain (zero domain overlap across splits)",
        "splits": {
            "train": {"rows": int(len(train_df)), "phishing": int(train_df["is_phishing"].sum()), "legit": int((train_df["is_phishing"] == 0).sum())},
            "val": {"rows": int(len(val_df)), "phishing": int(val_df["is_phishing"].sum()), "legit": int((val_df["is_phishing"] == 0).sum())},
            "test": {"rows": int(len(test_df)), "phishing": int(test_df["is_phishing"].sum()), "legit": int((test_df["is_phishing"] == 0).sum())},
        },
        "path_presence_ratio_by_class": {
            str(cls): {str(k): float(v) for k, v in row.items()}
            for cls, row in path_crosstab.to_dict(orient="index").items()
        },
        "dataset_caveat": (
            "Chosen over PhiUSIIL for primary training because PhiUSIIL contained 0% legitimate URLs with paths, "
            "which caused severe path-length false positives. Only inference-time lexical/structural features are used; "
            "all external DNS/WHOIS/HTML columns in the source dataset are excluded."
        ),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }

    audit = json.loads(AUDIT_PATH.read_text(encoding="utf-8")) if AUDIT_PATH.exists() else {}
    audit["url_dataset"] = url_audit
    AUDIT_PATH.write_text(json.dumps(audit, indent=2), encoding="utf-8")
    print(f"Saved unbiased URL splits: train={len(train_df)}, val={len(val_df)}, test={len(test_df)}")


if __name__ == "__main__":
    main()
