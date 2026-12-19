"""Text normalization and safe embedded-URL extraction utilities."""

from __future__ import annotations

import re
from typing import List

from .url_features import normalize_url_string

# Matches http(s), hxxp(s), www., or bare domain/path links without swallowing trailing punctuation.
_URL_CANDIDATE_RE = re.compile(
    r"(?i)\b(?:"
    r"(?:hxxps?|https?|ftp)://[^\s<>\"'\]\)]+"
    r"|www\.[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/[^\s<>\"'\]\)]*)?"
    r"|(?:[a-z0-9-]+\.)+(?:com|net|org|edu|gov|in|uk|co\.uk|co\.in|info|biz|io|ai|co|me|xyz|top|club|online|site|shop|link|click|live|support|vip|tk|ml|ga|cf|gq|ru|cn|cc|pw|buzz|icu|cam|cfd|sbs|cyou|ly|gl|tv|app|dev|zip|mov|test)(?::\d{2,5})?(?:/[^\s<>\"'\]\)]*)?"
    r")"
)

_TRAILING_PUNCT = ".,;:!?\"')]>}"


def normalize_message_text(text: str) -> str:
    """Normalize whitespace and control chars while preserving meaning and links."""
    if not isinstance(text, str):
        return ""
    cleaned = text.replace("\x00", " ").replace("\r\n", "\n").replace("\r", "\n")
    # Collapse horizontal runs of spaces/tabs, keep single newlines for readability.
    cleaned = re.sub(r"[ \t\f\v]+", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def normalize_for_dedup(text: str) -> str:
    """Canonical lowercase key for duplicate detection across message datasets."""
    lowered = normalize_message_text(text).lower()
    lowered = re.sub(r"\s+", " ", lowered)
    return lowered


def extract_embedded_urls(text: str, max_urls: int = 10) -> List[str]:
    """Safely extract unique candidate URLs from text without making network calls."""
    if not text:
        return []
    # Also handle common defanged dot notation inside URLs like example[.]com
    prepared = text.replace("[.]", ".")
    seen: set[str] = set()
    found: List[str] = []
    for match in _URL_CANDIDATE_RE.finditer(prepared):
        candidate = match.group(0).rstrip(_TRAILING_PUNCT)
        # Skip plain email addresses (user@example.com)
        start = match.start()
        if start > 0 and prepared[start - 1] == "@":
            continue
        try:
            normalized, meta = normalize_url_string(candidate)
        except ValueError:
            continue
        key = (meta["hostname"] + meta["path"] + meta["query"]).lower()
        if key in seen:
            continue
        seen.add(key)
        found.append(normalized)
        if len(found) >= max_urls:
            break
    return found


def safe_text_preview(text: str, max_len: int = 96) -> str:
    """Create a short, single-line preview masking obvious long digit strings (OTPs/card-like)."""
    collapsed = re.sub(r"\s+", " ", (text or "").strip())
    masked = re.sub(r"\b\d{6,}\b", lambda m: m.group(0)[:2] + "*" * (len(m.group(0)) - 2), collapsed)
    if len(masked) <= max_len:
        return masked
    return masked[: max_len - 1].rstrip() + "…"
