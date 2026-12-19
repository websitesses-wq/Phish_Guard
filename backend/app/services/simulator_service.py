"""Fictional phishing and social-engineering awareness scenarios (zero real malicious URLs)."""

from __future__ import annotations

from typing import Any

SIGNAL_OPTIONS: list[dict[str, str]] = [
    {"id": "suspicious_domain", "label": "Misleading / lookalike domain or subdomain"},
    {"id": "urgency", "label": "Urgency or artificial deadline"},
    {"id": "threat", "label": "Threat of suspension, penalty, or arrest"},
    {"id": "authority_impersonation", "label": "Authority / brand impersonation"},
    {"id": "secrecy", "label": "Secrecy or isolation pressure"},
    {"id": "payment_pressure", "label": "Payment, fee, or reward lure"},
    {"id": "credential_request", "label": "Request for OTP, password, or KYC details"},
    {"id": "none_safe", "label": "No major scam signal present"},
]

ACTION_OPTIONS: list[dict[str, str]] = [
    {"id": "avoid_and_verify", "label": "Do not click or reply; verify via an independent official channel"},
    {"id": "disconnect_and_report", "label": "Disconnect immediately; consult a trusted person or official authority"},
    {"id": "verify_before_clicking", "label": "Ignore the link and check directly inside the official app/account"},
    {"id": "safe_standard_followup", "label": "Treat as routine; follow up via the known office contact if needed"},
]

SCENARIOS: list[dict[str, Any]] = [
    {
        "id": "sc_bank_kyc_01",
        "title": "Urgent Bank KYC Suspension SMS",
        "channel": "SMS",
        "difficulty": "Beginner",
        "prompt": (
            "ALERT: Your retail bank account will be frozen in 2 hours because KYC expired. "
            "Update your PAN and OTP now at http://bank-kyc-update.secure-portal.test/login "
            "to keep access active."
        ),
        "expected_signals": ["suspicious_domain", "urgency", "threat", "authority_impersonation", "credential_request"],
        "expected_action": "avoid_and_verify",
        "explanation": (
            "Banks do not ask for OTPs through SMS links or threaten sudden freezes in 2 hours. "
            "Notice the misleading subdomain ('bank-kyc-update' under an unrelated 'secure-portal.test' domain), "
            "artificial deadline, and credential request."
        ),
    },
    {
        "id": "sc_digital_arrest_02",
        "title": "Digital-Arrest Impersonation Notice",
        "channel": "Message / Video Call Claim",
        "difficulty": "Intermediate",
        "prompt": (
            "OFFICIAL NOTICE — Cyber Enforcement Unit: An illegal parcel linked to your ID was intercepted. "
            "A non-bailable warrant is pending. Stay on this video call, do NOT tell your family or bank, "
            "and transfer a refundable clearance deposit immediately to avoid arrest."
        ),
        "expected_signals": ["threat", "authority_impersonation", "secrecy", "payment_pressure", "urgency"],
        "expected_action": "disconnect_and_report",
        "explanation": (
            "No law-enforcement agency conducts 'digital arrests' over video calls, demands secrecy from family, "
            "or requests a 'refundable clearance deposit'. Fear, authority impersonation, and isolation are combined "
            "to stop victims from verifying."
        ),
    },
    {
        "id": "sc_parcel_fee_03",
        "title": "Small Customs Fee Delivery Text",
        "channel": "SMS",
        "difficulty": "Beginner",
        "prompt": (
            "Express Courier: Delivery attempt failed (Ref #84021). Pay a $1.95 redelivery fee today at "
            "http://parcel-redeliver-fee.test/pay or your parcel returns to sender tonight."
        ),
        "expected_signals": ["suspicious_domain", "urgency", "authority_impersonation", "payment_pressure"],
        "expected_action": "verify_before_clicking",
        "explanation": (
            "Attackers use tiny fees ($1–$3) to look harmless while harvesting card details on spoofed checkout pages. "
            "Always check tracking directly inside the courier's real website or app."
        ),
    },
    {
        "id": "sc_it_reset_04",
        "title": "Internal IT Password Reset Email",
        "channel": "Email",
        "difficulty": "Intermediate",
        "prompt": (
            "From: it-helpdesk@company-support-reset.test\n"
            "Subject: Mandatory Mailbox Password Verification\n\n"
            "All staff must re-enter their current password and 2FA backup code within 30 minutes at "
            "https://webmail-login-verify.test/auth to prevent email deletion."
        ),
        "expected_signals": ["suspicious_domain", "urgency", "threat", "authority_impersonation", "credential_request"],
        "expected_action": "avoid_and_verify",
        "explanation": (
            "Legitimate IT teams never ask for your current password or 2FA backup codes via email links. "
            "The sender domain and login link do not match a real corporate webmail portal."
        ),
    },
    {
        "id": "sc_dentist_benign_05",
        "title": "Routine Clinic Appointment Reminder",
        "channel": "SMS",
        "difficulty": "Beginner",
        "prompt": (
            "Reminder: Your routine check-up with Oakwood Dental Clinic is scheduled for Tuesday at 11:00 AM. "
            "No reply is needed. If you wish to reschedule, call the clinic front desk using the number on your appointment card."
        ),
        "expected_signals": ["none_safe"],
        "expected_action": "safe_standard_followup",
        "explanation": (
            "This message contains no embedded links, no payment or credential request, no threat, and encourages "
            "using the phone number you already have. Still stay cautious if anything seems unexpected."
        ),
    },
    {
        "id": "sc_lottery_claim_06",
        "title": "Unexpected Prize / Refund Lure",
        "channel": "Email",
        "difficulty": "Beginner",
        "prompt": (
            "Congratulations! Your email was randomly selected for a $2,500 loyalty cash refund. "
            "Claim within 24 hours by sending your bank account details and a $45 release charge at "
            "http://claim-reward-now.test/bonus."
        ),
        "expected_signals": ["suspicious_domain", "urgency", "payment_pressure", "credential_request"],
        "expected_action": "avoid_and_verify",
        "explanation": (
            "Paying a 'release charge' or giving bank details to claim an unsolicited prize is a classic advance-fee scam. "
            "Urgency is added so you act before questioning the claim."
        ),
    },
    {
        "id": "sc_ceo_giftcard_07",
        "title": "Confidential Executive Gift-Card Request",
        "channel": "Email",
        "difficulty": "Hard",
        "prompt": (
            "Are you at your desk? I'm in a board meeting and cannot take calls. Keep this confidential — "
            "I need you to purchase 5 digital gift cards right away and email me the redemption codes. "
            "I will reimburse you tomorrow."
        ),
        "expected_signals": ["urgency", "authority_impersonation", "secrecy", "payment_pressure"],
        "expected_action": "avoid_and_verify",
        "explanation": (
            "Business email compromise scams impersonate executives, insist you cannot call them, demand secrecy, "
            "and push irreversible gift-card payments. Always verify over a separate known channel."
        ),
    },
    {
        "id": "sc_lookalike_subdomain_08",
        "title": "Deceptive Brand Subdomain Link",
        "channel": "URL Inspection",
        "difficulty": "Hard",
        "prompt": (
            "Inspect this link received in a chat message:\n"
            "https://accounts.trusted-cloud-service.com.verify-session.test/signin?redirect=true"
        ),
        "expected_signals": ["suspicious_domain", "credential_request"],
        "expected_action": "avoid_and_verify",
        "explanation": (
            "Read domains from right to left before the first '/'. The real registrable domain here is "
            "'verify-session.test' — everything to its left is just a subdomain designed to imitate a trusted service."
        ),
    },
    {
        "id": "sc_qr_upi_09",
        "title": "Fake Marketplace QR Refund Pressure",
        "channel": "Chat Message",
        "difficulty": "Intermediate",
        "prompt": (
            "I sent your buyer refund by mistake to the wrong wallet. Scan this QR code and enter your UPI PIN "
            "right now so the $180 refund goes back into your account immediately."
        ),
        "expected_signals": ["urgency", "payment_pressure", "credential_request"],
        "expected_action": "avoid_and_verify",
        "explanation": (
            "You never enter a UPI PIN or scan a payment QR code to *receive* money — entering a PIN always authorizes "
            "an outgoing transfer."
        ),
    },
    {
        "id": "sc_meeting_benign_10",
        "title": "Team Meeting Reschedule Note",
        "channel": "Email",
        "difficulty": "Beginner",
        "prompt": (
            "Hi team, could we move Thursday's sprint review from 2:00 PM to 3:30 PM? "
            "Please share your availability in the normal project calendar when you get a chance."
        ),
        "expected_signals": ["none_safe"],
        "expected_action": "safe_standard_followup",
        "explanation": (
            "Routine workplace coordination with no links, no urgent threat, no secrecy, and no request for money or "
            "credentials. As always, verify via the normal calendar or team chat."
        ),
    },
]

_BY_ID = {s["id"]: s for s in SCENARIOS}


class SimulatorService:
    def list_scenarios(self) -> dict[str, Any]:
        public_scenarios = [
            {
                "id": s["id"],
                "title": s["title"],
                "channel": s["channel"],
                "difficulty": s["difficulty"],
                "prompt": s["prompt"],
            }
            for s in SCENARIOS
        ]
        return {
            "scenarios": public_scenarios,
            "signal_options": SIGNAL_OPTIONS,
            "action_options": ACTION_OPTIONS,
            "note": "All scenarios are fictional awareness exercises and contain no real malicious links.",
        }

    def grade_attempt(self, scenario_id: str, selected_signals: list[str], selected_action: str) -> dict[str, Any]:
        sc = _BY_ID.get(scenario_id)
        if not sc:
            raise KeyError(f"Unknown scenario_id: {scenario_id}")

        expected_sig = set(sc["expected_signals"])
        chosen_sig = set(selected_signals)
        action_ok = selected_action == sc["expected_action"]

        # Scoring: up to 50 points for action choice + 50 points for F1 signal match (0..100).
        tp = len(expected_sig & chosen_sig)
        fp = len(chosen_sig - expected_sig)
        fn = len(expected_sig - chosen_sig)
        sig_f1 = (2 * tp) / (2 * tp + fp + fn) if (2 * tp + fp + fn) > 0 else 0.0
        score = int(round((50 if action_ok else 0) + 50 * sig_f1))
        fully_correct = action_ok and chosen_sig == expected_sig

        return {
            "scenario_id": scenario_id,
            "correct": fully_correct,
            "action_correct": action_ok,
            "score": score,
            "signal_match_pct": int(round(sig_f1 * 100)),
            "expected_signals": sorted(expected_sig),
            "expected_action": sc["expected_action"],
            "missed_signals": sorted(expected_sig - chosen_sig),
            "extra_signals": sorted(chosen_sig - expected_sig),
            "explanation": sc["explanation"],
        }
