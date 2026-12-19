"""Optional threat-intelligence domain reputation adapter.

Enforces three explicit states: 'malicious', 'no_result', and 'unavailable'.
Never converts 'no_result' or 'unavailable' into proof of safety.
"""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone

import httpx

from ..config import settings
from ..persistence.db import MetadataStore
from ..schemas.contracts import ReputationResult
from ..security.redaction import hash_indicator


class ReputationService:
    def __init__(self, store: MetadataStore) -> None:
        self.store = store

    def _active_provider(self) -> str | None:
        if settings.reputation_provider == "virustotal" and settings.vt_api_key:
            return "virustotal"
        if settings.reputation_provider in ("google_safe_browsing", "gsb") and settings.gsb_api_key:
            return "google_safe_browsing"
        if not settings.reputation_provider:
            if settings.vt_api_key:
                return "virustotal"
            if settings.gsb_api_key:
                return "google_safe_browsing"
        return None

    @property
    def is_configured(self) -> bool:
        return self._active_provider() is not None

    @property
    def provider_name(self) -> str | None:
        return self._active_provider()

    def lookup(self, domain_or_url: str, domain_display: str, requested: bool) -> ReputationResult:
        if not requested:
            return ReputationResult(
                provider=self._active_provider(),
                domain_queried=domain_display,
                status="not_requested",
                detail="External domain reputation lookup was not requested for this check.",
                checked_at=None,
            )

        provider = self._active_provider()
        now_iso = datetime.now(timezone.utc).isoformat()
        if not provider:
            return ReputationResult(
                provider=None,
                domain_queried=domain_display,
                status="unavailable",
                detail=(
                    "No external reputation provider is configured on the server. "
                    "An unavailable lookup is not evidence that the link is safe."
                ),
                checked_at=now_iso,
            )

        # Check short-lived hash-keyed cache first.
        d_hash = hash_indicator(domain_display.lower())
        cached = self.store.get_reputation_cache(provider, d_hash)
        if cached:
            state = cached["result_state"]
            detail = (
                "Cached confirmed malicious report from external provider."
                if state == "malicious"
                else "No reputation record was returned (cached). This is not proof of safety."
            )
            return ReputationResult(
                provider=provider,
                domain_queried=domain_display,
                status=state,
                detail=detail,
                checked_at=cached["timestamp"],
                cached=True,
            )

        try:
            if provider == "virustotal":
                state = self._query_virustotal(domain_or_url)
            else:
                state = self._query_safe_browsing(domain_or_url)
        except Exception:
            return ReputationResult(
                provider=provider,
                domain_queried=domain_display,
                status="unavailable",
                detail=(
                    "External reputation lookup timed out or could not be reached. "
                    "Continuing with local model evidence only; this is not proof of safety."
                ),
                checked_at=now_iso,
            )

        expires = (datetime.now(timezone.utc) + timedelta(seconds=settings.reputation_cache_ttl_s)).isoformat()
        self.store.set_reputation_cache(provider, d_hash, state, expires)
        if state == "malicious":
            detail = f"{provider} reported malicious indicators for this domain/URL."
        else:
            detail = "No reputation record was returned. Absence of a report is not evidence of safety."
        return ReputationResult(
            provider=provider,
            domain_queried=domain_display,
            status=state,
            detail=detail,
            checked_at=now_iso,
        )

    def _query_virustotal(self, url_str: str) -> str:
        url_id = base64.urlsafe_b64encode(url_str.encode("utf-8")).decode("ascii").rstrip("=")
        endpoint = f"https://www.virustotal.com/api/v3/urls/{url_id}"
        headers = {"x-apikey": settings.vt_api_key}
        with httpx.Client(timeout=settings.reputation_timeout_s) as client:
            resp = client.get(endpoint, headers=headers)
        if resp.status_code == 404:
            return "no_result"
        resp.raise_for_status()
        stats = resp.json().get("data", {}).get("attributes", {}).get("last_analysis_stats", {})
        if int(stats.get("malicious", 0)) > 0:
            return "malicious"
        return "no_result"

    def _query_safe_browsing(self, url_str: str) -> str:
        endpoint = f"https://safebrowsing.googleapis.com/v4/threatMatches:find?key={settings.gsb_api_key}"
        payload = {
            "client": {"clientId": "phishguard", "clientVersion": "1.0.0"},
            "threatInfo": {
                "threatTypes": ["MALWARE", "SOCIAL_ENGINEERING", "UNWANTED_SOFTWARE"],
                "platformTypes": ["ANY_PLATFORM"],
                "threatEntryTypes": ["URL"],
                "threatEntries": [{"url": url_str}],
            },
        }
        with httpx.Client(timeout=settings.reputation_timeout_s) as client:
            resp = client.post(endpoint, json=payload)
        resp.raise_for_status()
        matches = resp.json().get("matches", [])
        return "malicious" if matches else "no_result"
