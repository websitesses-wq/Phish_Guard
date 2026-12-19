"""Rule-based social-engineering tactic indicators.

Clearly labeled as 'indicator_rules_only' because uploaded datasets provide
binary ham/spam labels without multi-label tactic annotations.
"""

from __future__ import annotations

import re

from ..schemas.contracts import TacticIndicatorItem

_TACTIC_SPECS: list[tuple[str, str, re.Pattern[str], str]] = [
    (
        "urgency",
        "Urgency / Time Pressure",
        re.compile(
            r"\b(urgent|urgently|immediately|act now|act fast|right now|asap|limited time|limited offer|"
            r"expire[sd]?|expiring|final notice|last chance|hurry|within \d+ ?(?:hour|hr|minute|min|day)s?|today only|deadline)\b",
            re.I,
        ),
        "Pressures quick action so the recipient has less time to verify the request.",
    ),
    (
        "threat",
        "Threat / Fear Induction",
        re.compile(
            r"\b(suspend(?:ed)?|terminat(?:e|ed)|blocked|frozen|freeze|deactivat(?:e|ed)|locked out|"
            r"legal action|arrest|warrant|police|court|lawsuit|penalt(?:y|ies)|fine|prosecut(?:e|ion)|"
            r"account will be closed|failure to comply|unauthorized access)\b",
            re.I,
        ),
        "Uses fear of account loss, penalties, or legal consequences to force compliance.",
    ),
    (
        "authority_impersonation",
        "Authority / Brand Impersonation",
        re.compile(
            r"\b(bank|rbi|irs|income tax|tax department|customs|cbi|cyber cell|enforcement|"
            r"government|ministry|official notice|court order|fedex|dhl|ups|postal service|"
            r"amazon|paypal|microsoft|apple|google|security team|support team|fraud department|it helpdesk|administrator)\b",
            re.I,
        ),
        "References an organization, agency, or support desk; verify independently through an official channel.",
    ),
    (
        "secrecy",
        "Secrecy / Isolation",
        re.compile(
            r"\b(confidential|keep (?:this )?(?:secret|private|confidential)|do not share|do not tell|don'?t tell|"
            r"do not inform|strictly private|remain on (?:the )?(?:call|line|video)|disconnect nobody|"
            r"undisclosed|discreet)\b",
            re.I,
        ),
        "Discourages checking with family, colleagues, or official support channels.",
    ),
    (
        "payment_pressure",
        "Payment / Financial Lure",
        re.compile(
            r"\b(pay now|payment required|transfer|wire money|upi|deposit|processing fee|customs fee|"
            r"overdue|invoice attached|refund|claim (?:now|your|prize)|cash prize|lottery|jackpot|"
            r"gift card|won a|free prize|credit card|debit card|bank account|crypto|bitcoin)\b",
            re.I,
        ),
        "Requests money, fees, deposits, or uses financial rewards to lure a response.",
    ),
    (
        "credential_request",
        "Credential / Personal Data Request",
        re.compile(
            r"\b(password|passcode|otp|one[- ]time password|pin|cvv|ssn|aadhaar|pan card|"
            r"verify your account|confirm your identity|update your (?:account|details|kyc|billing)|"
            r"sign in (?:now|here|immediately)|log ?in (?:now|here|immediately)|username and password|kyc)\b",
            re.I,
        ),
        "Asks for sign-in credentials, verification codes, KYC details, or identity information.",
    ),
]


def detect_tactic_indicators(text: str) -> list[TacticIndicatorItem]:
    """Return all six tactic checks with matched phrases, explicitly flagged as rule-based."""
    items: list[TacticIndicatorItem] = []
    source_text = text or ""
    for tactic, label, pattern, explanation in _TACTIC_SPECS:
        matches: list[str] = []
        seen: set[str] = set()
        for m in pattern.finditer(source_text):
            phrase = m.group(0).strip()
            key = phrase.lower()
            if key not in seen:
                seen.add(key)
                matches.append(phrase)
            if len(matches) >= 5:
                break
        items.append(
            TacticIndicatorItem(
                tactic=tactic,
                label=label,
                detected=bool(matches),
                source="indicator_rules_only",
                matched_phrases=matches,
                explanation=explanation,
            )
        )
    return items
