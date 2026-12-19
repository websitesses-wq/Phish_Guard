"""Versioned lexical and structural URL feature extractor.

Single source of truth imported by both offline training scripts and live
FastAPI inference so training/serving feature schemas cannot drift.
Never opens, crawls, resolves DNS, or contacts any submitted URL.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import math
import re
from collections import Counter
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

SCHEMA_VERSION = "url-features-v1"
MAX_URL_LENGTH = 2048

SUSPICIOUS_TLDS = frozenset({
    "xyz", "top", "club", "info", "biz", "click", "link", "site", "online",
    "live", "shop", "vip", "work", "support", "rest", "tk", "ml", "ga", "cf",
    "gq", "pw", "cc", "ru", "su", "buzz", "icu", "cam", "cfd", "sbs", "cyou",
    "monster", "quest", "beauty", "hair", "autos", "boats", "loan", "win",
    "download", "zip", "mov",
})

SHORTENER_DOMAINS = frozenset({
    "bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "is.gd", "buff.ly",
    "adf.ly", "rb.gy", "cutt.ly", "shorturl.at", "tiny.cc", "soo.gd",
    "bit.do", "mcaf.ee", "rebrand.ly", "lnkd.in", "t.ly",
})

AUTH_TOKENS = frozenset({
    "login", "logon", "signin", "sign-in", "signup", "verify", "verification",
    "validate", "confirm", "account", "auth", "authenticate", "oauth", "sso",
    "password", "passwd", "passcode", "otp", "pin", "reset", "recover",
    "unlock", "suspended", "suspend", "security", "secure", "update", "webscr",
    "credential", "credentials", "kyc", "aadhaar", "pan",
})

FINANCIAL_TOKENS = frozenset({
    "bank", "banking", "netbanking", "pay", "payment", "payments", "wallet",
    "billing", "invoice", "refund", "claim", "prize", "lottery", "reward",
    "bonus", "cash", "gift", "card", "credit", "debit", "upi", "wire",
    "transfer", "tax", "fine", "penalty", "checkout", "escrow",
})

URGENCY_TOKENS = frozenset({
    "urgent", "immediate", "immediately", "alert", "warning", "action",
    "required", "notice", "expire", "expired", "expires", "limit", "limited",
    "blocked", "locked", "freeze", "frozen", "deactivate", "final", "now",
    "appeal", "dispute", "helpdesk", "support",
})

BRAND_TOKENS = frozenset({
    "paypal", "apple", "icloud", "microsoft", "office365", "outlook",
    "google", "gmail", "amazon", "aws", "netflix", "facebook", "meta",
    "instagram", "whatsapp", "linkedin", "twitter", "telegram", "chase",
    "wellsfargo", "citibank", "hsbc", "barclays", "sbi", "hdfc", "icici",
    "axisbank", "kotak", "paytm", "phonepe", "gpay", "fedex", "dhl", "ups",
    "usps", "indiapost", "irctc", "coinbase", "binance", "steam", "adobe",
    "dropbox", "docusign",
})

MULTI_PART_TLDS = frozenset({
    "co.uk", "org.uk", "gov.uk", "ac.uk", "co.in", "org.in", "gov.in",
    "nic.in", "ac.in", "com.au", "net.au", "org.au", "co.jp", "ne.jp",
    "com.br", "co.nz", "com.sg", "co.za", "com.mx", "com.cn",
})

SPECIAL_CHARS_RE = re.compile(r"[^a-zA-Z0-9]")
TOKEN_SPLIT_RE = re.compile(r"[^a-z0-9]+")
ENCODED_HEX_RE = re.compile(r"%[0-9a-fA-F]{2}")
HEX_HOST_RE = re.compile(r"^(?:0x[0-9a-f]+|\d+)$", re.I)

# Ordered feature schema: keep stable across training and inference.
FEATURE_NAMES: tuple[str, ...] = (
    "url_length",
    "hostname_length",
    "path_length",
    "query_length",
    "tld_length",
    "dot_count",
    "digit_count",
    "digit_ratio",
    "hyphen_count",
    "hyphen_in_host_count",
    "underscore_count",
    "slash_count",
    "question_count",
    "equals_count",
    "ampersand_count",
    "at_symbol_count",
    "percent_count",
    "encoded_hex_count",
    "special_char_count",
    "special_char_ratio",
    "uppercase_ratio",
    "subdomain_count",
    "hostname_label_count",
    "max_label_length",
    "avg_label_length",
    "digits_in_host_count",
    "digits_in_host_ratio",
    "is_ip_literal",
    "has_port",
    "has_non_standard_port",
    "has_punycode",
    "has_double_slash_in_path",
    "uses_shortener",
    "has_suspicious_tld",
    "hostname_entropy",
    "url_entropy",
    "path_segment_count",
    "query_param_count",
    "has_fragment",
    "has_auth_token",
    "has_financial_token",
    "has_urgency_token",
    "suspicious_token_count",
    "brand_in_subdomain_or_path",
    "brand_hyphenated_domain",
    "has_suspicious_extension",
)

FEATURE_SCHEMA_CHECKSUM = hashlib.sha256(
    json.dumps({"version": SCHEMA_VERSION, "features": list(FEATURE_NAMES)}, sort_keys=True).encode("utf-8")
).hexdigest()[:16]

SUSPICIOUS_EXTENSIONS = frozenset({
    ".exe", ".apk", ".scr", ".bat", ".cmd", ".ps1", ".vbs", ".js",
    ".msi", ".zip", ".rar", ".7z", ".iso", ".jar", ".php", ".cgi",
})

FEATURE_DESCRIPTIONS: dict[str, tuple[str, str]] = {
    "url_length": ("URL length", "Total character count of the submitted URL string."),
    "hostname_length": ("Hostname length", "Length of the domain/host portion of the link."),
    "path_length": ("Path length", "Length of the URL path after the hostname."),
    "query_length": ("Query string length", "Length of parameters after the '?' character."),
    "tld_length": ("Top-level domain length", "Character length of the ending domain suffix."),
    "dot_count": ("Dot count", "Number of '.' separators across the URL."),
    "digit_count": ("Digit count", "Number of numeric digits appearing in the URL."),
    "digit_ratio": ("Digit ratio", "Share of characters in the URL that are digits."),
    "hyphen_count": ("Hyphen count", "Number of '-' characters in the full URL."),
    "hyphen_in_host_count": ("Hyphens in domain", "Number of '-' characters inside the hostname."),
    "underscore_count": ("Underscore count", "Number of '_' characters in the URL."),
    "slash_count": ("Slash count", "Number of '/' separators in the URL."),
    "question_count": ("Question mark count", "Number of '?' characters indicating query sections."),
    "equals_count": ("Equals sign count", "Number of '=' key-value separators."),
    "ampersand_count": ("Ampersand count", "Number of '&' query separators."),
    "at_symbol_count": ("'@' symbol count", "Presence of '@', which can obscure the real destination host."),
    "percent_count": ("Percent encoding count", "Number of '%' characters used for URL encoding."),
    "encoded_hex_count": ("Hex-encoded sequences", "Count of '%XX' encoded byte sequences."),
    "special_char_count": ("Special character count", "Count of non-alphanumeric symbols."),
    "special_char_ratio": ("Special character ratio", "Proportion of non-alphanumeric characters."),
    "uppercase_ratio": ("Uppercase ratio", "Proportion of uppercase letters in the URL."),
    "subdomain_count": ("Subdomain depth", "Number of subdomain levels before the registrable domain."),
    "hostname_label_count": ("Hostname labels", "Dot-separated labels forming the hostname."),
    "max_label_length": ("Longest host label", "Length of the longest dot-separated hostname label."),
    "avg_label_length": ("Average host label length", "Mean length of hostname labels."),
    "digits_in_host_count": ("Digits in hostname", "Number of numeric characters inside the hostname."),
    "digits_in_host_ratio": ("Hostname digit ratio", "Share of hostname characters that are numeric."),
    "is_ip_literal": ("IP address host", "Hostname is a raw IPv4/IPv6 or numeric IP literal instead of a domain name."),
    "has_port": ("Explicit port number", "URL specifies a network port explicitly."),
    "has_non_standard_port": ("Non-standard port", "URL specifies a port other than 80 or 443."),
    "has_punycode": ("Punycode label", "Hostname contains 'xn--' internationalized encoding often used in lookalike domains."),
    "has_double_slash_in_path": ("Double slash in path", "Extra '//' appears inside the path component."),
    "uses_shortener": ("URL shortener domain", "Domain matches a known link-shortening service that hides the final destination."),
    "has_suspicious_tld": ("Uncommon/high-abuse TLD", "Top-level domain appears in a list frequently observed in disposable links."),
    "hostname_entropy": ("Hostname randomness", "Shannon entropy of the hostname; high values can indicate generated domains."),
    "url_entropy": ("URL randomness", "Shannon entropy of the full URL string."),
    "path_segment_count": ("Path segment count", "Number of non-empty folder/file segments in the path."),
    "query_param_count": ("Query parameter count", "Number of key-value parameters in the query string."),
    "has_fragment": ("URL fragment present", "Contains a '#' fragment identifier."),
    "has_auth_token": ("Account/auth wording", "Contains tokens like login, verify, password, otp, or account."),
    "has_financial_token": ("Payment/financial wording", "Contains tokens like bank, payment, refund, invoice, or prize."),
    "has_urgency_token": ("Urgency wording", "Contains tokens like urgent, alert, suspended, or expired."),
    "suspicious_token_count": ("Flagged token count", "Total distinct account, financial, or urgency keywords matched."),
    "brand_in_subdomain_or_path": ("Brand-like token placement", "A well-known brand-like token appears in a subdomain or path rather than the core domain."),
    "brand_hyphenated_domain": ("Brand-like hyphenated host", "A brand-like token appears combined with extra text/hyphens in the registrable domain."),
    "has_suspicious_extension": ("Executable/script path extension", "Path ends in a file extension commonly abused for scripts, archives, or login lures."),
}


def shannon_entropy(text: str) -> float:
    if not text:
        return 0.0
    counts = Counter(text)
    length = len(text)
    return -sum((c / length) * math.log2(c / length) for c in counts.values())


def _split_domain_parts(hostname: str) -> tuple[str, str, str]:
    """Return (subdomain, registrable_domain, tld) without network/PSL downloads."""
    host = hostname.lower().rstrip(".")
    if not host:
        return "", "", ""
    if host.startswith("www."):
        host = host[4:]
    labels = [p for p in host.split(".") if p]
    if len(labels) < 2:
        return "", host, ""
    tail2 = ".".join(labels[-2:])
    if tail2 in MULTI_PART_TLDS and len(labels) >= 3:
        tld = tail2
        reg = ".".join(labels[-3:])
        sub = ".".join(labels[:-3])
    else:
        tld = labels[-1]
        reg = ".".join(labels[-2:])
        sub = ".".join(labels[:-2])
    return sub, reg, tld


def _is_ip_literal(hostname: str) -> bool:
    if not hostname:
        return False
    cleaned = hostname.strip("[]")
    try:
        ipaddress.ip_address(cleaned)
        return True
    except ValueError:
        pass
    if HEX_HOST_RE.match(cleaned):
        return True
    parts = cleaned.split(".")
    if len(parts) == 4 and all(HEX_HOST_RE.match(p) for p in parts):
        return True
    return False


def normalize_url_string(raw_url: str) -> tuple[str, dict[str, Any]]:
    """Safely normalize a URL string without any network I/O."""
    text = (raw_url or "").strip().strip("<>\"'")
    if not text:
        raise ValueError("URL must not be empty.")
    if len(text) > MAX_URL_LENGTH:
        raise ValueError(f"URL exceeds maximum allowed length of {MAX_URL_LENGTH} characters.")
    if any(ch in text for ch in ("\r", "\n", "\x00")):
        raise ValueError("URL contains disallowed control characters.")

    # Defang common inert representations only if explicitly present.
    working = re.sub(r"^hxxps?://", lambda m: "https://" if "s" in m.group(0).lower() else "http://", text, flags=re.I)
    working = working.replace("[.]", ".")

    has_explicit_scheme = bool(re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", working))
    if not has_explicit_scheme:
        if re.match(r"^(javascript|data|vbscript|file):", working, flags=re.I):
            raise ValueError("Unsupported URL scheme. Provide an http(s) web address.")
        to_parse = "http://" + working
    else:
        scheme_candidate = working.split("://", 1)[0].lower()
        if scheme_candidate not in ("http", "https", "ftp"):
            raise ValueError("Unsupported URL scheme. Provide an http(s) web address.")
        to_parse = working

    parts = urlsplit(to_parse)
    hostname = (parts.hostname or "").lower().rstrip(".")
    if not hostname or ("." not in hostname and not _is_ip_literal(hostname) and hostname != "localhost"):
        raise ValueError("Enter a valid domain name or URL (for example, https://example.com/page).")

    try:
        port = parts.port
    except ValueError as exc:
        raise ValueError("URL contains an invalid port number.") from exc

    sub, reg, tld = _split_domain_parts(hostname) if not _is_ip_literal(hostname) else ("", hostname, "")
    return working, {
        "normalized_url": working,
        "scheme": parts.scheme.lower() if has_explicit_scheme else "unspecified",
        "has_explicit_scheme": has_explicit_scheme,
        "hostname": hostname,
        "subdomain": sub,
        "registrable_domain": reg,
        "tld": tld,
        "port": port,
        "path": parts.path or "",
        "query": parts.query or "",
        "fragment": parts.fragment or "",
        "has_userinfo": "@" in (parts.netloc or ""),
        "is_ip_literal": _is_ip_literal(hostname),
    }


def extract_url_features(raw_url: str) -> tuple[dict[str, float], dict[str, Any]]:
    """Return ordered lexical/structural features and safe parsed metadata."""
    normalized, meta = normalize_url_string(raw_url)
    # Strip scheme and leading 'www.' when computing length/char stats so
    # HTTP vs HTTPS or www vs apex do not become brittle dataset shortcuts.
    without_scheme = re.sub(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", "", normalized)
    if without_scheme.lower().startswith("www."):
        without_scheme = without_scheme[4:]

    hostname = meta["hostname"]
    host_no_www = hostname[4:] if hostname.startswith("www.") else hostname
    path = meta["path"]
    query = meta["query"]
    fragment = meta["fragment"]
    tld = meta["tld"]
    sub = meta["subdomain"]
    reg = meta["registrable_domain"]
    port = meta["port"]
    is_ip = meta["is_ip_literal"]

    url_len = len(without_scheme)
    host_len = len(host_no_www)
    path_len = len(path)
    query_len = len(query)
    tld_len = len(tld)

    digit_count = sum(ch.isdigit() for ch in without_scheme)
    alpha_chars = [ch for ch in without_scheme if ch.isalpha()]
    upper_count = sum(ch.isupper() for ch in alpha_chars)
    special_count = len(SPECIAL_CHARS_RE.findall(without_scheme))
    encoded_hex_count = len(ENCODED_HEX_RE.findall(without_scheme))

    host_labels = [p for p in host_no_www.split(".") if p] if not is_ip else [host_no_www]
    subdomain_count = len([p for p in sub.split(".") if p]) if sub else 0
    max_label_len = max((len(p) for p in host_labels), default=0)
    avg_label_len = (sum(len(p) for p in host_labels) / len(host_labels)) if host_labels else 0.0
    digits_in_host = sum(ch.isdigit() for ch in host_no_www)

    # Tokenize decoded path, query, and subdomain safely for lexical checks.
    decoded_lower = unquote(without_scheme).lower()
    all_tokens = {t for t in TOKEN_SPLIT_RE.split(decoded_lower) if t}
    sub_and_path_tokens = {t for t in TOKEN_SPLIT_RE.split(f"{sub} {unquote(path)} {unquote(query)}".lower()) if t}
    reg_stem = reg.split(".", 1)[0].lower() if reg else ""
    reg_tokens = {t for t in TOKEN_SPLIT_RE.split(reg_stem) if t}

    auth_hits = all_tokens & AUTH_TOKENS
    fin_hits = all_tokens & FINANCIAL_TOKENS
    urg_hits = all_tokens & URGENCY_TOKENS
    brand_in_sub_or_path = 1.0 if any(b in sub_and_path_tokens for b in BRAND_TOKENS) else 0.0
    # E.g. paypal-verify.xyz or secure-amazon-login.com (brand token combined with other text)
    brand_hyphen_domain = 0.0
    if not is_ip and reg_stem:
        for b in BRAND_TOKENS:
            if b in reg_tokens and reg_stem != b:
                brand_hyphen_domain = 1.0
                break
            if b in reg_stem and reg_stem != b and ("-" in reg_stem or any(c.isdigit() for c in reg_stem)):
                brand_hyphen_domain = 1.0
                break

    path_segments = [seg for seg in path.split("/") if seg]
    query_params = parse_qs(query, keep_blank_values=True)
    path_lower = path.lower()
    has_suspicious_ext = 1.0 if any(path_lower.endswith(ext) for ext in SUSPICIOUS_EXTENSIONS) else 0.0
    host_for_shortener = host_no_www.lower()

    features: dict[str, float] = {
        "url_length": float(url_len),
        "hostname_length": float(host_len),
        "path_length": float(path_len),
        "query_length": float(query_len),
        "tld_length": float(tld_len),
        "dot_count": float(without_scheme.count(".")),
        "digit_count": float(digit_count),
        "digit_ratio": float(digit_count / max(url_len, 1)),
        "hyphen_count": float(without_scheme.count("-")),
        "hyphen_in_host_count": float(host_no_www.count("-")),
        "underscore_count": float(without_scheme.count("_")),
        "slash_count": float(without_scheme.count("/")),
        "question_count": float(without_scheme.count("?")),
        "equals_count": float(without_scheme.count("=")),
        "ampersand_count": float(without_scheme.count("&")),
        "at_symbol_count": float(without_scheme.count("@")),
        "percent_count": float(without_scheme.count("%")),
        "encoded_hex_count": float(encoded_hex_count),
        "special_char_count": float(special_count),
        "special_char_ratio": float(special_count / max(url_len, 1)),
        "uppercase_ratio": float(upper_count / max(len(alpha_chars), 1)),
        "subdomain_count": float(subdomain_count),
        "hostname_label_count": float(len(host_labels)),
        "max_label_length": float(max_label_len),
        "avg_label_length": float(round(avg_label_len, 4)),
        "digits_in_host_count": float(digits_in_host),
        "digits_in_host_ratio": float(digits_in_host / max(host_len, 1)),
        "is_ip_literal": 1.0 if is_ip else 0.0,
        "has_port": 1.0 if port is not None else 0.0,
        "has_non_standard_port": 1.0 if (port is not None and port not in (80, 443)) else 0.0,
        "has_punycode": 1.0 if "xn--" in host_no_www else 0.0,
        "has_double_slash_in_path": 1.0 if "//" in path else 0.0,
        "uses_shortener": 1.0 if (host_for_shortener in SHORTENER_DOMAINS or reg in SHORTENER_DOMAINS) else 0.0,
        "has_suspicious_tld": 1.0 if tld.lower() in SUSPICIOUS_TLDS else 0.0,
        "hostname_entropy": float(round(shannon_entropy(host_no_www), 4)),
        "url_entropy": float(round(shannon_entropy(without_scheme), 4)),
        "path_segment_count": float(len(path_segments)),
        "query_param_count": float(len(query_params)),
        "has_fragment": 1.0 if fragment else 0.0,
        "has_auth_token": 1.0 if auth_hits else 0.0,
        "has_financial_token": 1.0 if fin_hits else 0.0,
        "has_urgency_token": 1.0 if urg_hits else 0.0,
        "suspicious_token_count": float(len(auth_hits | fin_hits | urg_hits)),
        "brand_in_subdomain_or_path": brand_in_sub_or_path,
        "brand_hyphenated_domain": brand_hyphen_domain,
        "has_suspicious_extension": has_suspicious_ext,
    }

    # Ensure strictly ordered keys matching FEATURE_NAMES.
    ordered = {name: features[name] for name in FEATURE_NAMES}
    meta["matched_tokens"] = sorted(auth_hits | fin_hits | urg_hits)[:12]
    return ordered, meta


def feature_vector(features: dict[str, float]) -> list[float]:
    return [float(features[name]) for name in FEATURE_NAMES]


def schema_metadata() -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "schema_checksum": FEATURE_SCHEMA_CHECKSUM,
        "feature_count": len(FEATURE_NAMES),
        "feature_names": list(FEATURE_NAMES),
    }
