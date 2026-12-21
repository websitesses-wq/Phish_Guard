"""Comprehensive functional, API, security, and privacy tests for PhishGuard.

Covers DPR test matrix items T-01 through T-16:
- No outbound network access during URL feature extraction
- Feature schema checksum consistency
- Validation error contracts (empty/long URLs, spoofed/corrupt images)
- Combined message + embedded URLs + OCR origin tagging
- Reputation states (no_result/unavailable never treated as proof of safety)
- Partial result behavior when a module is unavailable
- Privacy verification (no raw text/URLs/image bytes saved when history disabled or enabled)
- Simulator grading & scoring
- Drift alert triggering without automatic retraining
"""

from __future__ import annotations

import io
import socket
import sqlite3
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import settings
from app.features.url_features import (
    FEATURE_NAMES,
    FEATURE_SCHEMA_CHECKSUM,
    extract_url_features,
    normalize_url_string,
)
from app.main import app


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    # Isolate pytest from the runtime SQLite database so tests never leave rows behind.
    orig_db = settings.db_path
    temp_db = tmp_path_factory.mktemp("pg_db") / "test_phishguard.db"
    object.__setattr__(settings, "db_path", temp_db)
    try:
        with TestClient(app) as tc:
            yield tc
    finally:
        object.__setattr__(settings, "db_path", orig_db)


def _make_png_bytes(width: int = 120, height: int = 60, color=(255, 255, 255)) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (width, height), color)
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_url_feature_extraction_no_network_access():
    """T-01 / FR-04: Verify URL parsing and feature extraction perform zero socket/network calls."""
    with patch.object(socket, "create_connection", side_effect=AssertionError("Network access forbidden!")):
        with patch.object(socket, "getaddrinfo", side_effect=AssertionError("DNS resolution forbidden!")):
            feats, meta = extract_url_features("http://paypal-verify-login.secure-portal.test/signin?step=2")
    assert len(feats) == len(FEATURE_NAMES)
    assert meta["hostname"] == "paypal-verify-login.secure-portal.test"
    assert feats["brand_in_subdomain_or_path"] == 1.0 or feats["brand_hyphenated_domain"] == 1.0
    assert feats["has_auth_token"] == 1.0
    assert len(FEATURE_SCHEMA_CHECKSUM) == 16


def test_url_validation_empty_and_too_long(client: TestClient):
    """T-02 & T-03: Empty and overly long URLs return structured 422 errors."""
    r_empty = client.post("/api/v1/analyze/url", json={"url": "   "})
    assert r_empty.status_code == 422
    body = r_empty.json()
    assert body["status"] == "error"
    assert body["error"]["code"] == "EMPTY_URL"

    r_long = client.post("/api/v1/analyze/url", json={"url": "https://example.test/" + "a" * 2100})
    assert r_long.status_code == 422
    assert r_long.json()["status"] == "error"


def test_url_ip_literal_and_subdomains(client: TestClient):
    """T-04: IP literal URL returns extracted feature flags and structured SHAP explanation."""
    r = client.post("/api/v1/analyze/url", json={"url": "http://198.51.100.42/login/verify.php", "include_reputation": True})
    assert r.status_code == 200
    data = r.json()
    assert data["request_id"].startswith("pg_")
    assert data["input_type"] == "url"
    assert data["risk"]["category"] in ("LOW", "MEDIUM", "HIGH")
    assert data["url_results"][0]["parsed"]["is_ip_literal"] is True
    # T-10/T-11: Reputation unconfigured returns unavailable (never silently LOW/safe)
    assert data["url_results"][0]["reputation"]["status"] == "unavailable"
    assert "not proof of safety" in data["url_results"][0]["reputation"]["detail"].lower() or "not evidence" in data["url_results"][0]["reputation"]["detail"].lower()
    if data["module_statuses"]["url_model"] == "completed":
        assert len(data["url_results"][0]["shap_features"]) > 0


def test_message_legit_and_urgent_with_two_urls(client: TestClient):
    """T-05, T-06, T-07: Legitimate message vs urgent phishing message with two embedded URLs."""
    r_legit = client.post(
        "/api/v1/analyze/message",
        json={"text": "Hi Sam, thanks for sending the notes. See you at the Thursday meeting."},
    )
    assert r_legit.status_code == 200
    assert r_legit.json()["message_result"]["tactic_source_note"].startswith("Rule-based indicators only")

    r_scam = client.post(
        "/api/v1/analyze/message",
        json={
            "text": (
                "URGENT: Your account is suspended. Transfer fee immediately and enter OTP at "
                "http://verify-one.test/login or http://verify-two.test/pay. Do not share this message."
            ),
            "extract_urls": True,
        },
    )
    assert r_scam.status_code == 200
    scam = r_scam.json()
    assert len(scam["url_results"]) == 2
    assert all(u["origin"] == "message_embedded_url" for u in scam["url_results"])
    detected_tactics = {t["tactic"] for t in scam["message_result"]["tactic_indicators"] if t["detected"]}
    assert "urgency" in detected_tactics
    assert "payment_pressure" in detected_tactics
    assert "secrecy" in detected_tactics


def test_screenshot_spoofed_extension_rejected(client: TestClient):
    """T-09: Text file disguised as .png is rejected before OCR with structured error."""
    r = client.post(
        "/api/v1/analyze/screenshot",
        files={"file": ("fake.png", b"not actually a png image payload", "image/png")},
        data={"analyse_after_ocr": "true"},
    )
    assert r.status_code == 422
    body = r.json()
    assert body["status"] == "error"
    assert body["error"]["code"] == "INVALID_SCREENSHOT"


def test_combined_preserves_provenance_and_ocr_flag(client: TestClient):
    """T-13: Combined flow distinguishes typed/OCR message origin from supplied URLs."""
    r = client.post(
        "/api/v1/analyze/combined",
        json={
            "message_text": "Urgent alert: verify at http://embedded-link.test/kyc",
            "urls": ["https://docs.python.org/3/"],
            "ocr_origin": True,
            "save_history": False,
        },
    )
    assert r.status_code == 200
    data = r.json()
    assert data["message_result"]["origin"] == "ocr_extracted_text"
    origins = {u["origin"] for u in data["url_results"]}
    assert "ocr_extracted_url" in origins
    assert "user_submitted_url" in origins
    assert data["history_saved"] is False


def test_history_disabled_persists_no_raw_input(client: TestClient):
    """T-14: When save_history is False, secret sentinel text never enters SQLite."""
    sentinel = "SUPER_SECRET_UNIQUE_SENTINEL_99887766"
    r = client.post("/api/v1/analyze/message", json={"text": sentinel, "save_history": False})
    assert r.status_code == 200
    assert r.json()["history_saved"] is False

    db_path = client.app.state.container.store.db_path
    with sqlite3.connect(str(db_path)) as conn:
        for (tbl,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table'"):
            rows = conn.execute(f"SELECT * FROM {tbl}").fetchall()
            for row in rows:
                assert sentinel not in str(row)


def test_history_enabled_saves_metadata_only_and_deletes(client: TestClient):
    """FR-12: Opt-in history stores redacted metadata only and can be deleted cleanly."""
    sentinel_url = "https://private-domain-check.test/secret/path?token=xyz123secret"
    r = client.post("/api/v1/analyze/url", json={"url": sentinel_url, "save_history": True})
    assert r.status_code == 200
    req_id = r.json()["request_id"]
    assert r.json()["history_saved"] is True

    db_path = client.app.state.container.store.db_path
    with sqlite3.connect(str(db_path)) as conn:
        rows = conn.execute("SELECT safe_summary FROM analysis_record WHERE request_id=?", (req_id,)).fetchall()
        assert len(rows) == 1
        assert "xyz123secret" not in rows[0][0]
        assert "/secret/path" not in rows[0][0]

    r_del = client.delete(f"/api/v1/history/{req_id}")
    assert r_del.status_code == 200


def test_simulator_grading_and_wrong_answer(client: TestClient):
    """T-15: Wrong simulator answer returns explanation and updated partial score."""
    scenarios = client.get("/api/v1/simulator/scenarios").json()["scenarios"]
    assert len(scenarios) >= 8
    first = scenarios[0]

    r = client.post(
        "/api/v1/simulator/attempts",
        json={
            "scenario_id": first["id"],
            "selected_signals": ["none_safe"],
            "selected_action": "safe_standard_followup",
            "save_progress": False,
        },
    )
    assert r.status_code == 200
    res = r.json()["result"]
    assert res["correct"] is False
    assert res["score"] < 100
    assert len(res["explanation"]) > 20


def test_drift_simulation_triggers_alert_without_retraining(client: TestClient):
    """T-16: Controlled distribution shift triggers review alert; automatic_retraining stays False."""
    r_sim = client.post("/api/v1/monitoring/simulate-drift", json={"shift_type": "long_urls_with_symbols"})
    assert r_sim.status_code == 200
    mon = client.get("/api/v1/monitoring/summary").json()
    drift = mon["drift"]
    assert drift["automatic_retraining"] is False
    assert drift["labels_available"] is False
    assert drift["includes_simulated_shift"] is True
    assert drift["review_alert"] is True or drift["status"] in ("drift_alert", "watch")

    # Clean up simulated samples after test.
    r_reset = client.post("/api/v1/monitoring/simulate-drift", json={"shift_type": "reset"})
    assert r_reset.status_code == 200


def test_health_endpoint_contract(client: TestClient):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    data = r.json()
    assert data["modules"]["database"]["raw_inputs_retained"] is False
    assert "url_model" in data["modules"]
    assert "message_model" in data["modules"]
    assert "ocr" in data["modules"]


def test_screenshot_valid_png_accepted(client: TestClient):
    """T-08: Valid PNG passes validation and returns structured OCR status (never crashes)."""
    png = _make_png_bytes()
    r = client.post(
        "/api/v1/analyze/screenshot",
        files={"file": ("blank.png", png, "image/png")},
        data={"analyse_after_ocr": "false"},
    )
    assert r.status_code == 200
    ocr = r.json()["ocr_result"]
    assert ocr["engine"] == "PaddleOCR"
    assert ocr["image_deleted"] is True
    assert ocr["status"] in ("completed", "unavailable", "failed")


def test_partial_result_when_url_model_missing(client: TestClient):
    """T-12: If URL model is unavailable, API returns partial result conservatively (never silently LOW)."""
    container = client.app.state.container
    orig_avail = container.url_adapter.available
    try:
        container.url_adapter.available = False
        r = client.post("/api/v1/analyze/url", json={"url": "https://example.test/check", "include_reputation": True})
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "partial"
        assert body["module_statuses"]["url_model"] == "unavailable"
        assert body["risk"]["category"] != "LOW"
    finally:
        container.url_adapter.available = orig_avail


def test_per_device_history_isolation(client: TestClient):
    """Saved metadata history is strictly isolated per X-Device-Key header."""
    h_a = {"X-Device-Key": "dev_device_alpha_0001"}
    h_b = {"X-Device-Key": "dev_device_beta_0002"}

    ra = client.post("/api/v1/analyze/url", json={"url": "https://alpha-only.test/check", "save_history": True}, headers=h_a)
    assert ra.status_code == 200
    req_a = ra.json()["request_id"]

    # Device B cannot see or delete Device A's saved entry.
    assert req_a not in [i["request_id"] for i in client.get("/api/v1/history", headers=h_b).json()["items"]]
    assert client.delete(f"/api/v1/history/{req_a}", headers=h_b).status_code == 404
    assert client.delete("/api/v1/history", headers=h_b).json()["deleted_count"] == 0

    # Device A sees and can delete its own entry cleanly.
    assert req_a in [i["request_id"] for i in client.get("/api/v1/history", headers=h_a).json()["items"]]
    assert client.delete(f"/api/v1/history/{req_a}", headers=h_a).status_code == 200
    assert req_a not in [i["request_id"] for i in client.get("/api/v1/history", headers=h_a).json()["items"]]
