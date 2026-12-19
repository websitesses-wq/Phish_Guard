"""Evidence-preserving risk assessment engine using validation-selected thresholds."""

from __future__ import annotations

from typing import Any

from ..schemas.contracts import (
    EvidenceItem,
    MessageAnalysisDetail,
    RecommendationItem,
    ReputationResult,
    RiskCategory,
    RiskSummary,
    UrlAnalysisDetail,
)

_ORDER = {"LOW": 0, "MEDIUM": 1, "HIGH": 2}


class RiskEngine:
    def __init__(self, policy: dict[str, Any]) -> None:
        self.policy = policy
        self.policy_version = str(policy.get("policy_version", "risk-policy-v1"))
        url_t = policy.get("url_thresholds", {})
        msg_t = policy.get("message_thresholds", {})
        self.url_med = float(url_t.get("medium_threshold", 0.30))
        self.url_high = float(url_t.get("high_threshold", 0.70))
        self.msg_med = float(msg_t.get("medium_threshold", 0.30))
        self.msg_high = float(msg_t.get("high_threshold", 0.70))
        self.disclaimer = str(
            policy.get(
                "disclaimer",
                "PhishGuard provides an automated, indicative assessment for awareness and decision support. "
                "It can make mistakes and cannot guarantee that a URL, message or screenshot is safe or malicious. "
                "Do not rely on it as the only security control. Verify unexpected requests through an independently "
                "obtained official contact channel.",
            )
        )

    def classify_url_prob(self, prob: float) -> RiskCategory:
        if prob >= self.url_high:
            return "HIGH"
        if prob >= self.url_med:
            return "MEDIUM"
        return "LOW"

    def classify_message_prob(self, prob: float) -> RiskCategory:
        if prob >= self.msg_high:
            return "HIGH"
        if prob >= self.msg_med:
            return "MEDIUM"
        return "LOW"

    def aggregate(
        self,
        *,
        url_results: list[UrlAnalysisDetail],
        message_result: MessageAnalysisDetail | None,
        reputation_results: list[ReputationResult],
        module_statuses: dict[str, str],
        evidence: list[EvidenceItem],
    ) -> tuple[RiskSummary, list[RecommendationItem]]:
        categories: list[RiskCategory] = []
        reasons: list[str] = []

        if message_result and message_result.module_status == "completed" and message_result.risk_category:
            categories.append(message_result.risk_category)
            reasons.append(f"message model rated {message_result.risk_category}")

        for u in url_results:
            if u.module_status == "completed" and u.risk_category:
                categories.append(u.risk_category)
                reasons.append(f"URL check ({u.parsed.get('hostname', 'link')}) rated {u.risk_category}")

        has_malicious_rep = any(r.status == "malicious" for r in reputation_results)
        if has_malicious_rep:
            categories.append("HIGH")
            reasons.append("external reputation reported malicious indicators")

        # Partial flag when any requested/expected analysis module failed or was unavailable.
        partial_statuses = {"unavailable", "failed", "partial"}
        is_partial = any(
            st in partial_statuses
            for k, st in module_statuses.items()
            if k != "reputation"  # Keep reputation shown separately, also note in rationale.
        )
        rep_unavailable = any(r.status == "unavailable" for r in reputation_results)
        rep_no_result = any(r.status == "no_result" for r in reputation_results)

        if not categories:
            # Never silently call an unchecked/failed submission LOW without warning.
            final_cat: RiskCategory = "MEDIUM"
            rationale = (
                "No detection module produced a completed score. Treating result conservatively as MEDIUM "
                "for manual review — unavailable checks do not imply safety."
            )
            is_partial = True
        else:
            final_cat = max(categories, key=lambda c: _ORDER[c])
            # Mild conservative escalation if multiple distinct social-engineering rule indicators trigger on a borderline LOW message.
            detected_tactics = (
                [t.tactic for t in message_result.tactic_indicators if t.detected]
                if message_result
                else []
            )
            if final_cat == "LOW" and len(detected_tactics) >= 3:
                final_cat = "MEDIUM"
                reasons.append(f"{len(detected_tactics)} rule-based social-engineering indicators matched")
            rationale = "Combined from completed modules: " + "; ".join(reasons) + "."

        if rep_unavailable:
            rationale += " External reputation lookup was unavailable (not checked)."
        elif rep_no_result:
            rationale += " External reputation returned no record (not proof of safety)."
        if is_partial:
            rationale += " One or more analysis modules returned incomplete results."

        recs = self._build_recommendations(
            final_cat=final_cat,
            url_results=url_results,
            message_result=message_result,
            has_malicious_rep=has_malicious_rep,
            is_partial=is_partial,
            rep_no_result=rep_no_result,
            rep_unavailable=rep_unavailable,
        )
        return (
            RiskSummary(category=final_cat, score=None, rationale=rationale, is_partial=is_partial),
            recs,
        )

    def _build_recommendations(
        self,
        *,
        final_cat: RiskCategory,
        url_results: list[UrlAnalysisDetail],
        message_result: MessageAnalysisDetail | None,
        has_malicious_rep: bool,
        is_partial: bool,
        rep_no_result: bool,
        rep_unavailable: bool,
    ) -> list[RecommendationItem]:
        recs: list[RecommendationItem] = []
        triggers = [t.tactic.upper() for t in (message_result.tactic_indicators if message_result else []) if t.detected]

        if final_cat == "HIGH":
            recs.append(RecommendationItem(
                code="DO_NOT_INTERACT",
                priority="high",
                text="Do not click links, sign in, transfer money, download files, or share one-time passwords from this submission.",
                trigger_evidence=triggers or ["HIGH_RISK_SCORE"],
            ))
            recs.append(RecommendationItem(
                code="VERIFY_WITH_OFFICIAL_CHANNEL",
                priority="high",
                text="If this claims to be from a bank, courier, or public authority, contact them independently using an official app, website, or phone number you already know.",
                trigger_evidence=triggers or (["REPUTATION_MALICIOUS"] if has_malicious_rep else ["HIGH_RISK_SCORE"]),
            ))
        elif final_cat == "MEDIUM":
            recs.append(RecommendationItem(
                code="VERIFY_BEFORE_ACTING",
                priority="medium",
                text="Pause before entering credentials, personal details, or payment information. Confirm the sender and destination through an independent official channel.",
                trigger_evidence=triggers or ["MEDIUM_RISK_SCORE"],
            ))
        else:
            recs.append(RecommendationItem(
                code="NO_STRONG_SIGNAL_CAUTION",
                priority="low",
                text="No strong warning signal was found in the available checks. Automated checks cannot guarantee safety — stay cautious if a request is unexpected.",
                trigger_evidence=["LOW_RISK_AVAILABLE_CHECKS"],
            ))

        if message_result and any(t.tactic == "secrecy" and t.detected for t in message_result.tactic_indicators):
            recs.append(RecommendationItem(
                code="CHECK_WITH_TRUSTED_PERSON",
                priority="high",
                text="Requests for secrecy or staying on a live call are common coercion tactics. Disconnect and check with a trusted family member, colleague, or official helpdesk.",
                trigger_evidence=["SECRECY"],
            ))

        if url_results and any(u.parsed.get("is_ip_literal") or u.parsed.get("uses_shortener") for u in url_results if u.parsed):
            recs.append(RecommendationItem(
                code="INSPECT_DESTINATION",
                priority="medium",
                text="Shortened links and raw IP addresses hide the real organization behind a website. Avoid entering credentials until you confirm the exact official domain.",
                trigger_evidence=["URL_OBFUSCATION"],
            ))

        if rep_no_result:
            recs.append(RecommendationItem(
                code="NO_REPUTATION_RECORD",
                priority="low",
                text="No reputation record was returned for at least one checked domain. Newly created phishing domains often have no prior record — do not treat this as proof of safety.",
                trigger_evidence=["REPUTATION_NO_RESULT"],
            ))

        if rep_unavailable or is_partial:
            recs.append(RecommendationItem(
                code="PARTIAL_COVERAGE",
                priority="medium",
                text="One or more checks were unavailable or incomplete. Treat this report as partial and apply extra manual verification.",
                trigger_evidence=["PARTIAL_ANALYSIS"],
            ))

        return recs
