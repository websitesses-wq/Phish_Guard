"""Prepare and audit the uploaded email/SMS datasets for message classification.

Produces leakage-checked train/validation/test splits and a full provenance
audit JSON in Trained_Models/dataset_audit.json.
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
from sklearn.model_selection import train_test_split

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.features.text_utils import normalize_for_dedup, normalize_message_text

DATASETS_DIR = ROOT / "Datasets"
OUT_DIR = ROOT / "Trained_Models" / "data_prepared"
AUDIT_PATH = ROOT / "Trained_Models" / "dataset_audit.json"


def _file_md5(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_csv_flexible(path: Path) -> tuple[pd.DataFrame, str]:
    for enc in ("utf-8", "utf-8-sig", "latin-1", "cp1252"):
        try:
            return pd.read_csv(path, encoding=enc), enc
        except UnicodeDecodeError:
            continue
    raise RuntimeError(f"Could not decode {path}")


def _extract_schema(df: pd.DataFrame, filename: str) -> tuple[pd.DataFrame, str]:
    cols = set(df.columns)
    if {"text", "spam"}.issubset(cols):
        out = pd.DataFrame({"text": df["text"].astype(str), "label": df["spam"].astype(int)})
        return out, "email"
    if {"Category", "Message"}.issubset(cols):
        mapped = df["Category"].astype(str).str.strip().str.lower().map({"ham": 0, "spam": 1})
        out = pd.DataFrame({"text": df["Message"].astype(str), "label": mapped})
        return out, "sms"
    if {"v1", "v2"}.issubset(cols):
        # Recover any text split across stray Unnamed columns in classic SMS CSVs.
        extra_cols = [c for c in df.columns if str(c).startswith("Unnamed:")]
        combined = df["v2"].fillna("").astype(str)
        for c in extra_cols:
            part = df[c].fillna("").astype(str)
            combined = combined.where(part == "", combined + " " + part)
        mapped = df["v1"].astype(str).str.strip().str.lower().map({"ham": 0, "spam": 1})
        out = pd.DataFrame({"text": combined, "label": mapped})
        return out, "sms"
    if {"email_text", "label"}.issubset(cols):
        mapped = df["label"].astype(str).str.strip().str.lower().map({"ham": 0, "spam": 1, "0": 0, "1": 1})
        out = pd.DataFrame({"text": df["email_text"].astype(str), "label": mapped})
        return out, "synthetic_email"
    raise ValueError(f"Unrecognized columns in {filename}: {list(df.columns)}")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    AUDIT_PATH.parent.mkdir(parents=True, exist_ok=True)

    csv_files = sorted(DATASETS_DIR.glob("*.csv"))
    if not csv_files:
        raise FileNotFoundError(f"No CSV files found in {DATASETS_DIR}")

    seen_md5: dict[str, str] = {}
    file_audits: list[dict[str, Any]] = []
    real_frames: list[pd.DataFrame] = []
    synthetic_frames: list[pd.DataFrame] = []

    for path in csv_files:
        md5 = _file_md5(path)
        size = path.stat().st_size
        df_raw, enc = _load_csv_flexible(path)
        norm_df, source_type = _extract_schema(df_raw, path.name)
        null_rows = int(norm_df["label"].isna().sum() + norm_df["text"].str.strip().eq("").sum())
        norm_df = norm_df.dropna(subset=["label"]).copy()
        norm_df["label"] = norm_df["label"].astype(int)
        norm_df["text"] = norm_df["text"].map(normalize_message_text)
        norm_df = norm_df[norm_df["text"].str.len() > 0].copy()
        norm_df["dedup_key"] = norm_df["text"].map(normalize_for_dedup)
        unique_count = int(norm_df["dedup_key"].nunique())
        dup_ratio = 1.0 - (unique_count / max(len(norm_df), 1))

        entry: dict[str, Any] = {
            "filename": path.name,
            "bytes": size,
            "md5": md5,
            "encoding": enc,
            "raw_rows": int(len(df_raw)),
            "raw_columns": [str(c) for c in df_raw.columns],
            "detected_source_type": source_type,
            "invalid_or_empty_rows": null_rows,
            "unique_messages": unique_count,
            "duplicate_ratio": round(dup_ratio, 4),
            "class_counts_raw": {str(k): int(v) for k, v in norm_df["label"].value_counts().sort_index().items()},
            "action": "",
        }

        if md5 in seen_md5:
            entry["action"] = f"skipped_byte_identical_duplicate_of:{seen_md5[md5]}"
            file_audits.append(entry)
            continue
        seen_md5[md5] = path.name

        norm_df["source_file"] = path.name
        norm_df["source_type"] = source_type

        if source_type == "synthetic_email" or (unique_count <= 25 and dup_ratio > 0.8):
            # Keep tiny synthetic repeated datasets out of held-out evaluation metrics.
            entry["action"] = "isolated_as_synthetic_sanity_check_only"
            synthetic_frames.append(norm_df.drop_duplicates(subset=["dedup_key"]))
        elif source_type == "sms" and path.name in ("spam.csv", "spam email.csv"):
            # Skip latin-1 mojibake copies when identical-count UTF-8 spam-emails.csv is present.
            if (DATASETS_DIR / "spam-emails.csv").exists():
                entry["action"] = "skipped_latin1_reencoding_of:spam-emails.csv"
                file_audits.append(entry)
                continue
            entry["action"] = "included_in_primary_pool"
            norm_df["is_latin1_copy"] = True
            real_frames.append(norm_df)
        else:
            entry["action"] = "included_in_primary_pool"
            norm_df["is_latin1_copy"] = False
            real_frames.append(norm_df)

        file_audits.append(entry)

    # Concatenate with UTF-8 copies prioritized before latin-1 copies.
    combined = pd.concat(real_frames, ignore_index=True)
    combined = combined.sort_values(by=["is_latin1_copy", "source_type"]).drop(columns=["is_latin1_copy"])

    # Drop exact message rows from latin-1 copy that match a UTF-8 copy by prefix+label
    # (latin-1 corrupts UTF-8 characters like '£' -> 'Â£', producing fake non-duplicates).
    utf8_sms = combined[combined["source_file"] == "spam-emails.csv"]
    if not utf8_sms.empty:
        utf8_ascii_keys = set(
            utf8_sms["dedup_key"].str.encode("ascii", "ignore").str.decode("ascii").str.replace(r"\s+", "", regex=True)
        )
        is_lat_sms = combined["source_file"].isin(["spam.csv", "spam email.csv"])
        lat_ascii_keys = combined["dedup_key"].str.encode("ascii", "ignore").str.decode("ascii").str.replace(r"\s+", "", regex=True)
        corrupted_dups = is_lat_sms & lat_ascii_keys.isin(utf8_ascii_keys)
        dropped_encoding_dups = int(corrupted_dups.sum())
        combined = combined[~corrupted_dups].copy()
    else:
        dropped_encoding_dups = 0

    # Resolve any cross-file or intra-file label conflicts by dropping ambiguous texts.
    conflicts_per_key = combined.groupby("dedup_key")["label"].nunique()
    conflicting_keys = set(conflicts_per_key[conflicts_per_key > 1].index)
    combined = combined[~combined["dedup_key"].isin(conflicting_keys)].copy()

    before_dedup = len(combined)
    combined = combined.drop_duplicates(subset=["dedup_key"]).reset_index(drop=True)
    dropped_dups = before_dedup - len(combined)

    # Stratified split by (source_type, label) -> 70% train / 15% val / 15% test
    combined["strat_key"] = combined["source_type"] + "_" + combined["label"].astype(str)
    train_df, temp_df = train_test_split(
        combined, test_size=0.30, random_state=42, stratify=combined["strat_key"]
    )
    val_df, test_df = train_test_split(
        temp_df, test_size=0.50, random_state=42, stratify=temp_df["strat_key"]
    )

    cols = ["text", "label", "source_type", "source_file"]
    train_df[cols].to_csv(OUT_DIR / "messages_train.csv", index=False)
    val_df[cols].to_csv(OUT_DIR / "messages_val.csv", index=False)
    test_df[cols].to_csv(OUT_DIR / "messages_test.csv", index=False)

    if synthetic_frames:
        syn_df = pd.concat(synthetic_frames, ignore_index=True).drop_duplicates(subset=["dedup_key"])
        syn_df[cols].to_csv(OUT_DIR / "messages_synthetic_check.csv", index=False)
        synthetic_count = int(len(syn_df))
    else:
        synthetic_count = 0

    # Verify zero leakage across splits.
    assert set(train_df["dedup_key"]).isdisjoint(set(val_df["dedup_key"]))
    assert set(train_df["dedup_key"]).isdisjoint(set(test_df["dedup_key"]))
    assert set(val_df["dedup_key"]).isdisjoint(set(test_df["dedup_key"]))

    # Compute simple length statistics for datasheet.
    combined["char_len"] = combined["text"].str.len()
    split_summary = {}
    for name, frame in [("train", train_df), ("val", val_df), ("test", test_df)]:
        split_summary[name] = {
            "total": int(len(frame)),
            "label_counts": {str(k): int(v) for k, v in frame["label"].value_counts().sort_index().items()},
            "source_counts": {str(k): int(v) for k, v in frame["source_type"].value_counts().items()},
        }

    audit = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "message_datasets": {
            "files": file_audits,
            "encoding_duplicates_dropped": dropped_encoding_dups,
            "exact_duplicates_dropped": dropped_dups,
            "label_conflicts_dropped": int(len(conflicting_keys)),
            "total_unique_real_messages": int(len(combined)),
            "synthetic_sanity_check_unique": synthetic_count,
            "char_length_stats": {
                "p50": float(combined["char_len"].median()),
                "p95": float(combined["char_len"].quantile(0.95)),
                "max": int(combined["char_len"].max()),
            },
            "splits": split_summary,
            "zero_overlap_verified": True,
            "note": (
                "Byte-identical duplicate CSVs and latin-1 re-encoded copies of the SMS dataset "
                "were removed prior to splitting. The small repeated synthetic CSV (10 unique rows) "
                "is isolated as a sanity-check set rather than mixed into held-out evaluation."
            ),
        },
    }
    AUDIT_PATH.write_text(json.dumps(audit, indent=2), encoding="utf-8")
    print(f"Prepared {len(combined)} unique real messages -> train={len(train_df)}, val={len(val_df)}, test={len(test_df)}")
    print(f"Isolated synthetic sanity-check rows: {synthetic_count}")
    print(f"Saved audit to {AUDIT_PATH}")


if __name__ == "__main__":
    main()
