"""Redaction helpers so raw messages, URLs, and credentials stay out of logs and SQLite."""

from __future__ import annotations

import hashlib
import re
from urllib.parse import urlsplit

_SECRET_RE = re.compile(r"(?i)(bearer\s+[a-z0-9\-_.]+|api[_-]?key=\S+|token=\S+)")


def hash_indicator(value: str) -> str:
    return hashlib.sha256((value or "").encode("utf-8")).hexdigest()[:24]


def redact_url_summary(normalized_url: str) -> str:
    """Return a minimal domain-level label without query strings, tokens, or full paths."""
    try:
        parts = urlsplit(normalized_url)
        host = (parts.hostname or "unknown-host").lower()
        seg_count = len([s for s in parts.path.split("/") if s])
        has_q = bool(parts.query)
        suffix = []
        if seg_count:
            suffix.append(f"{seg_count} path segment{'s' if seg_count != 1 else ''}")
        if has_q:
            suffix.append("query params")
        return f"{host} ({', '.join(suffix)})" if suffix else host
    except Exception:
        return "URL check (redacted)"


def redact_message_summary(char_count: int, url_count: int, ocr_origin: bool = False) -> str:
    prefix = "Screenshot text" if ocr_origin else "Message analysis"
    if url_count > 0:
        return f"{prefix} ({char_count} chars, {url_count} link{'s' if url_count != 1 else ''})"
    return f"{prefix} ({char_count} chars, no links)"


def sanitize_log_text(text: str) -> str:
    return _SECRET_RE.sub("[REDACTED]", text or "")
