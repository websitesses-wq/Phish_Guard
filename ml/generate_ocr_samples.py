"""Generate fictional test screenshots for PaddleOCR verification (zero real targets)."""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

OUT_DIR = Path(__file__).resolve().parents[1] / "Datasets" / "ocr_test_samples"

SAMPLES = [
    (
        "fictional_bank_urgency.png",
        "SECURITY ALERT",
        [
            "Dear Customer,",
            "Your online banking access has been suspended",
            "due to incomplete KYC verification.",
            "Complete verification within 24 hours at:",
            "http://verify-account-example.test/kyc/login",
            "Do not share this message with anyone.",
            "Failure to comply will freeze your account.",
        ],
        (248, 245, 245),
        (170, 50, 50),
    ),
    (
        "fictional_delivery_fee.png",
        "Parcel Notice",
        [
            "Your package #904821 could not be delivered.",
            "A pending customs fee of $2.50 is required",
            "today to prevent return to sender.",
            "Pay now: http://parcel-fee-notice.test/pay",
            "Reply STOP to opt out.",
        ],
        (252, 249, 242),
        (170, 110, 25),
    ),
    (
        "fictional_digital_arrest.png",
        "URGENT OFFICIAL NOTICE",
        [
            "This is the Cyber Enforcement Desk.",
            "A warrant has been issued regarding your",
            "identity documents. Remain on video call and",
            "keep this matter strictly confidential.",
            "Transfer a refundable verification deposit",
            "immediately to avoid arrest.",
        ],
        (245, 246, 250),
        (35, 50, 90),
    ),
    (
        "fictional_benign_reminder.png",
        "Appointment Reminder",
        [
            "Hi Sam,",
            "Just a reminder that your dentist appointment",
            "is scheduled for Thursday at 10:30 AM.",
            "Please call the front desk during office hours",
            "if you need to reschedule.",
            "Thank you!",
        ],
        (244, 250, 246),
        (45, 115, 78),
    ),
]


def _load_font(size: int) -> ImageFont.ImageFont:
    for candidate in (
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\calibri.ttf",
    ):
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size=size)
    return ImageFont.load_default()


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    title_font = _load_font(30)
    body_font = _load_font(23)
    meta_font = _load_font(16)

    for filename, title, lines, bg, accent in SAMPLES:
        img = Image.new("RGB", (900, 480), bg)
        draw = ImageDraw.Draw(img)
        draw.rectangle([0, 0, 900, 12], fill=accent)
        draw.rounded_rectangle([36, 40, 864, 430], radius=16, fill=(255, 255, 255), outline=(210, 214, 222), width=2)
        draw.text((70, 68), title, fill=accent, font=title_font)
        draw.line([(70, 116), (830, 116)], fill=(225, 228, 234), width=2)
        y = 142
        for line in lines:
            draw.text((70, y), line, fill=(32, 36, 44), font=body_font)
            y += 38
        draw.text((70, 396), "FICTIONAL TEST SAMPLE — FOR OCR EVALUATION ONLY", fill=(130, 136, 146), font=meta_font)
        img.save(OUT_DIR / filename, format="PNG")
    print(f"Generated {len(SAMPLES)} fictional OCR test images in {OUT_DIR}")


if __name__ == "__main__":
    main()
