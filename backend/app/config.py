"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
MODELS_DIR = ROOT_DIR / "Trained_Models"
DATA_DIR = ROOT_DIR / "backend" / "data"


@dataclass(frozen=True)
class Settings:
    app_name: str = "PhishGuard"
    api_prefix: str = "/api/v1"
    models_dir: Path = Path(os.getenv("PHISHGUARD_MODELS_DIR", str(MODELS_DIR)))
    db_path: Path = Path(os.getenv("PHISHGUARD_DB_PATH", str(DATA_DIR / "phishguard.db")))

    # Input limits
    max_url_length: int = int(os.getenv("PHISHGUARD_MAX_URL_LENGTH", "2048"))
    max_message_length: int = int(os.getenv("PHISHGUARD_MAX_MESSAGE_LENGTH", "15000"))
    max_combined_urls: int = int(os.getenv("PHISHGUARD_MAX_COMBINED_URLS", "10"))
    max_upload_bytes: int = int(os.getenv("PHISHGUARD_MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))
    max_image_width: int = int(os.getenv("PHISHGUARD_MAX_IMAGE_WIDTH", "4096"))
    max_image_height: int = int(os.getenv("PHISHGUARD_MAX_IMAGE_HEIGHT", "4096"))
    max_image_pixels: int = int(os.getenv("PHISHGUARD_MAX_IMAGE_PIXELS", "16000000"))

    # Optional external reputation provider (server-side env vars only)
    reputation_provider: str = os.getenv("PHISHGUARD_REPUTATION_PROVIDER", "").strip().lower()
    vt_api_key: str = os.getenv("PHISHGUARD_VT_API_KEY", "").strip()
    gsb_api_key: str = os.getenv("PHISHGUARD_GSB_API_KEY", "").strip()
    reputation_timeout_s: float = float(os.getenv("PHISHGUARD_REPUTATION_TIMEOUT_S", "4.0"))
    reputation_cache_ttl_s: int = int(os.getenv("PHISHGUARD_REPUTATION_CACHE_TTL_S", "3600"))

    # Model adapter selection (allows switching between DPR CatBoost and PPT XGBoost)
    url_model_variant: str = os.getenv("PHISHGUARD_URL_MODEL", "catboost").strip().lower()

    # Rate limit (requests per minute per client IP)
    rate_limit_rpm: int = int(os.getenv("PHISHGUARD_RATE_LIMIT_RPM", "120"))
    trust_proxy: bool = os.getenv("PHISHGUARD_TRUST_PROXY", "false").strip().lower() in ("1", "true", "yes")

    # CORS origins for local frontend development
    cors_origins: tuple[str, ...] = tuple(
        o.strip()
        for o in os.getenv(
            "PHISHGUARD_CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173",
        ).split(",")
        if o.strip()
    )

    @property
    def is_reputation_configured(self) -> bool:
        if self.reputation_provider == "virustotal" and self.vt_api_key:
            return True
        if self.reputation_provider in ("google_safe_browsing", "gsb") and self.gsb_api_key:
            return True
        if not self.reputation_provider and (self.vt_api_key or self.gsb_api_key):
            return True
        return False


settings = Settings()
