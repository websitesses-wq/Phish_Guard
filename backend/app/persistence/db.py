"""Minimal SQLite metadata store implementing all data-minimization tables.

Raw message bodies, original URLs, and screenshot image bytes are never stored.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..config import settings

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS analysis_record (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id TEXT NOT NULL UNIQUE,
    device_key TEXT NOT NULL DEFAULT 'legacy',
    input_type TEXT NOT NULL,
    safe_summary TEXT NOT NULL,
    created_at TEXT NOT NULL,
    risk_category TEXT NOT NULL,
    status TEXT NOT NULL,
    model_versions TEXT NOT NULL,
    policy_version TEXT NOT NULL,
    user_opt_in INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS analysis_evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_id INTEGER NOT NULL,
    source_module TEXT NOT NULL,
    finding_code TEXT NOT NULL,
    safe_summary TEXT NOT NULL,
    attribution_ref TEXT,
    FOREIGN KEY (analysis_id) REFERENCES analysis_record(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS module_event (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_id INTEGER,
    module_name TEXT NOT NULL,
    status TEXT NOT NULL,
    duration_ms REAL,
    provider_name TEXT,
    checked_at TEXT NOT NULL,
    FOREIGN KEY (analysis_id) REFERENCES analysis_record(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS simulator_progress (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_key TEXT NOT NULL,
    scenario_id TEXT NOT NULL,
    answer_code TEXT NOT NULL,
    correct INTEGER NOT NULL,
    score INTEGER NOT NULL,
    completed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS model_registry (
    model_id TEXT PRIMARY KEY,
    task TEXT NOT NULL,
    version TEXT NOT NULL,
    artifact_checksum TEXT,
    feature_schema TEXT,
    created_at TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS risk_policy_registry (
    policy_id TEXT PRIMARY KEY,
    version TEXT NOT NULL,
    threshold_config_ref TEXT,
    validation_report_ref TEXT,
    approved_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reputation_cache (
    provider TEXT NOT NULL,
    domain_hash TEXT NOT NULL,
    result_state TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    PRIMARY KEY (provider, domain_hash)
);

CREATE TABLE IF NOT EXISTS drift_observation (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    modality TEXT NOT NULL,
    feature_name TEXT NOT NULL,
    value REAL NOT NULL,
    observed_at TEXT NOT NULL,
    is_simulated INTEGER NOT NULL DEFAULT 0
);
"""


class MetadataStore:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or settings.db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(SCHEMA_SQL)
            # Migrate existing databases created before per-device history isolation.
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(analysis_record)").fetchall()}
            if "device_key" not in cols:
                conn.execute("ALTER TABLE analysis_record ADD COLUMN device_key TEXT NOT NULL DEFAULT 'legacy'")

    def register_model(
        self,
        model_id: str,
        task: str,
        version: str,
        artifact_checksum: str | None,
        feature_schema: str | None,
        active: bool = True,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO model_registry (model_id, task, version, artifact_checksum, feature_schema, created_at, active)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(model_id) DO UPDATE SET
                    artifact_checksum=excluded.artifact_checksum,
                    feature_schema=excluded.feature_schema,
                    active=excluded.active
                """,
                (model_id, task, version, artifact_checksum, feature_schema, now, 1 if active else 0),
            )

    def register_policy(self, policy_id: str, version: str, config_ref: str, approved_at: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO risk_policy_registry (policy_id, version, threshold_config_ref, validation_report_ref, approved_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(policy_id) DO UPDATE SET
                    version=excluded.version,
                    threshold_config_ref=excluded.threshold_config_ref,
                    approved_at=excluded.approved_at
                """,
                (policy_id, version, config_ref, "Trained_Models/risk_policy_v1.json", approved_at),
            )

    def save_analysis_metadata(
        self,
        *,
        request_id: str,
        device_key: str = "legacy",
        input_type: str,
        safe_summary: str,
        created_at: str,
        risk_category: str,
        status: str,
        model_versions: dict[str, str | None],
        policy_version: str,
        evidence_items: list[dict[str, Any]],
        module_events: list[dict[str, Any]],
    ) -> None:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO analysis_record
                (request_id, device_key, input_type, safe_summary, created_at, risk_category, status, model_versions, policy_version, user_opt_in)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                """,
                (
                    request_id,
                    device_key[:64],
                    input_type,
                    safe_summary[:140],
                    created_at,
                    risk_category,
                    status,
                    json.dumps(model_versions),
                    policy_version,
                ),
            )
            analysis_id = cur.lastrowid
            for ev in evidence_items[:20]:
                conn.execute(
                    """
                    INSERT INTO analysis_evidence (analysis_id, source_module, finding_code, safe_summary, attribution_ref)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        analysis_id,
                        ev.get("source_module", "unknown"),
                        ev.get("finding_code", "INFO"),
                        str(ev.get("summary", ""))[:200],
                        ev.get("origin"),
                    ),
                )
            for me in module_events:
                conn.execute(
                    """
                    INSERT INTO module_event (analysis_id, module_name, status, duration_ms, provider_name, checked_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        analysis_id,
                        me["module_name"],
                        me["status"],
                        me.get("duration_ms"),
                        me.get("provider_name"),
                        created_at,
                    ),
                )

    def list_history(self, limit: int = 100, offset: int = 0, device_key: str = "legacy") -> tuple[list[dict[str, Any]], int]:
        with self._lock, self._connect() as conn:
            total = int(
                conn.execute("SELECT COUNT(*) FROM analysis_record WHERE device_key = ?", (device_key[:64],)).fetchone()[0]
            )
            rows = conn.execute(
                """
                SELECT id, request_id, input_type, safe_summary, created_at, risk_category, status, model_versions, policy_version
                FROM analysis_record
                WHERE device_key = ?
                ORDER BY id DESC
                LIMIT ? OFFSET ?
                """,
                (device_key[:64], limit, offset),
            ).fetchall()
            items = []
            for r in rows:
                ev_rows = conn.execute(
                    "SELECT source_module, finding_code, safe_summary, attribution_ref FROM analysis_evidence WHERE analysis_id = ?",
                    (r["id"],),
                ).fetchall()
                items.append({
                    "request_id": r["request_id"],
                    "input_type": r["input_type"],
                    "safe_summary": r["safe_summary"],
                    "created_at": r["created_at"],
                    "risk_category": r["risk_category"],
                    "status": r["status"],
                    "model_versions": json.loads(r["model_versions"]),
                    "policy_version": r["policy_version"],
                    "evidence_preview": [dict(e) for e in ev_rows],
                })
            return items, total

    def delete_history_item(self, request_id: str, device_key: str = "legacy") -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM analysis_record WHERE request_id = ? AND device_key = ?",
                (request_id, device_key[:64]),
            )
            return cur.rowcount > 0

    def clear_history(self, device_key: str = "legacy") -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM analysis_record WHERE device_key = ?", (device_key[:64],))
            return cur.rowcount

    def record_drift_samples(self, modality: str, features: dict[str, float], is_simulated: bool = False) -> None:
        """Store anonymized numeric feature values only (never raw URLs/text)."""
        now = datetime.now(timezone.utc).isoformat()
        rows = [(modality, k, float(v), now, 1 if is_simulated else 0) for k, v in features.items()]
        with self._lock, self._connect() as conn:
            conn.executemany(
                "INSERT INTO drift_observation (modality, feature_name, value, observed_at, is_simulated) VALUES (?, ?, ?, ?, ?)",
                rows,
            )
            # Cap table size to the most recent 10,000 observations per modality.
            conn.execute(
                """
                DELETE FROM drift_observation
                WHERE id NOT IN (SELECT id FROM drift_observation ORDER BY id DESC LIMIT 20000)
                """
            )

    def fetch_drift_samples(self, modality: str, limit_per_feature: int = 2000) -> dict[str, list[float]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT feature_name, value FROM drift_observation
                WHERE modality = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (modality, limit_per_feature * 50),
            ).fetchall()
        grouped: dict[str, list[float]] = {}
        for r in rows:
            arr = grouped.setdefault(r["feature_name"], [])
            if len(arr) < limit_per_feature:
                arr.append(float(r["value"]))
        return grouped

    def clear_simulated_drift(self) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM drift_observation WHERE is_simulated = 1")
            return cur.rowcount

    def get_reputation_cache(self, provider: str, domain_hash: str) -> dict[str, Any] | None:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT result_state, timestamp, expires_at FROM reputation_cache
                WHERE provider = ? AND domain_hash = ? AND expires_at > ?
                """,
                (provider, domain_hash, now),
            ).fetchone()
            return dict(row) if row else None

    def set_reputation_cache(self, provider: str, domain_hash: str, result_state: str, expires_at: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO reputation_cache (provider, domain_hash, result_state, timestamp, expires_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(provider, domain_hash) DO UPDATE SET
                    result_state=excluded.result_state,
                    timestamp=excluded.timestamp,
                    expires_at=excluded.expires_at
                """,
                (provider, domain_hash, result_state, now, expires_at),
            )

    def save_simulator_attempt(
        self,
        session_key: str,
        scenario_id: str,
        answer_code: str,
        correct: bool,
        score: int,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO simulator_progress (session_key, scenario_id, answer_code, correct, score, completed_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (session_key, scenario_id, answer_code[:80], 1 if correct else 0, score, now),
            )

    def get_simulator_progress(self, session_key: str) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT scenario_id, correct, score, completed_at
                FROM simulator_progress
                WHERE session_key = ?
                ORDER BY id ASC
                """,
                (session_key,),
            ).fetchall()
        total_attempts = len(rows)
        correct_count = sum(int(r["correct"]) for r in rows)
        best_by_scenario: dict[str, int] = {}
        for r in rows:
            sid = r["scenario_id"]
            best_by_scenario[sid] = max(best_by_scenario.get(sid, 0), int(r["score"]))
        return {
            "session_key": session_key,
            "total_attempts": total_attempts,
            "correct_attempts": correct_count,
            "unique_scenarios_completed": len(best_by_scenario),
            "total_score": sum(best_by_scenario.values()),
            "scenario_scores": best_by_scenario,
        }

    def list_registered_models(self) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM model_registry ORDER BY active DESC, task ASC").fetchall()
            return [dict(r) for r in rows]

    def count_records(self) -> int:
        with self._lock, self._connect() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM analysis_record").fetchone()[0])

    def has_drift_simulation(self) -> bool:
        with self._lock, self._connect() as conn:
            cnt = int(conn.execute("SELECT COUNT(*) FROM drift_observation WHERE is_simulated = 1").fetchone()[0])
            return cnt > 0
