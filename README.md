# PhishGuard

An explainable phishing URL, message, and screenshot analysis platform built with FastAPI, React (TypeScript + Tailwind CSS), CatBoost, DistilBERT, SHAP, Integrated Gradients, and PaddleOCR.

## What It Includes

- **URL Inspection**: Safe string-only lexical/structural feature extraction (`url-features-v1`, zero outbound requests or DNS lookups), CatBoost classifier (with XGBoost comparison artifact), SHAP feature attributions, and optional domain reputation enrichment (`malicious` / `no_result` / `unavailable`).
- **Message & Email Analysis**: Fine-tuned DistilBERT classifier (10 epochs, best-validation checkpoint selected, temperature-scaled probabilities), Captum Integrated Gradients token attributions, embedded-URL extraction routed through the URL pipeline, and explicitly labeled rule-based social-engineering indicators (`urgency`, `threat`, `authority impersonation`, `secrecy`, `payment pressure`, `credential request`).
- **Screenshot OCR**: Strict PNG/JPEG magic-byte, MIME, size, and pixel-dimension validation before PaddleOCR text extraction. Editable OCR text review before scoring; uploaded bytes are discarded immediately after processing.
- **Combined Analysis**: Analyzes typed or OCR-extracted message text alongside embedded and supplied URLs while preserving source provenance for each piece of evidence.
- **Risk Assessment Engine**: Validation-selected thresholds (`risk-policy-v1`) separating model probabilities, external reputation results, and final `LOW` / `MEDIUM` / `HIGH` categories. Unavailable or `no_result` checks never map to safe.
- **Awareness Simulator**: 10 fictional social-engineering scenarios with multi-select signal identification, action selection, answer explanations, and scoring (no real malicious URLs).
- **Drift & Model Monitoring**: PSI-based feature distribution monitoring separated from measured performance degradation, model registry checksums, confusion matrices, ROC curves, and 10-epoch DistilBERT training logs. Automatic retraining is disabled.
- **Privacy by Default**: Raw messages, URLs, and image bytes are never stored in SQLite. Optional history saves redacted metadata summaries only and can be cleared anytime.

## Run Locally (Development)

```powershell
.\start.ps1
```
- Frontend: `http://localhost:5173`
- Backend API & Swagger docs: `http://127.0.0.1:8000/docs`

## Deploy as a Single Full-Stack App (Recommended)

The root [Dockerfile](Dockerfile) builds the React frontend **and** serves it from FastAPI on the same port — zero CORS setup and zero `API offline` errors. Do **not** deploy the whole app to Vercel alone, because Vercel serverless functions cannot host the Python ML stack (`PyTorch`, `DistilBERT`, `CatBoost`, `PaddleOCR`).

### Option 1: Hugging Face Spaces (Free, 16 GB RAM, Native Git LFS)
1. Create a new Space → SDK: **Docker** (Blank), Hardware: **CPU basic**.
2. Push this repo (with Git LFS enabled) to the Space remote.
3. The Dockerfile listens on port `7860` by default — open the Space URL and both the UI and ML API are live together.

### Option 2: Render / Railway / Fly.io / Google Cloud Run (4+ GB RAM)
1. Connect this GitHub repo and choose **Dockerfile** deployment (ensure Git LFS pulls `Trained_Models/message_distilbert/model/model.safetensors`, ~255 MB).
2. The container binds to `$PORT` automatically and serves both the React UI (`/`) and API (`/api/v1/*`).

### Optional Split Hosting (Vercel Frontend + Docker Backend)
If you host `frontend/` on Vercel separately, set `VITE_API_BASE_URL=https://<backend-url>/api/v1` in Vercel and `PHISHGUARD_CORS_ORIGINS=https://<your-vercel-domain>` on the backend.

## Optional Environment Variables (Server-Side Only)
| Variable | Purpose | Default |
|---|---|---|
| `PHISHGUARD_URL_MODEL` | `catboost` (default) or `xgboost` | `catboost` |
| `PHISHGUARD_REPUTATION_PROVIDER` | `virustotal` or `google_safe_browsing` | unset (`unavailable`) |
| `PHISHGUARD_VT_API_KEY` | VirusTotal v3 API key | unset |
| `PHISHGUARD_GSB_API_KEY` | Google Safe Browsing v4 API key | unset |
| `PHISHGUARD_CORS_ORIGINS` | Comma-separated allowed origins (split deploy only) | localhost origins |

## Tests & Retraining

```powershell
.\.venv\Scripts\python.exe -m pytest backend\tests -v
```

```powershell
.\.venv\Scripts\python.exe ml\prepare_messages.py
.\.venv\Scripts\python.exe ml\prepare_urls.py
.\.venv\Scripts\python.exe ml\train_url_models.py
.\.venv\Scripts\python.exe ml\train_message_models.py
.\.venv\Scripts\python.exe ml\calibrate_policy.py
```

## Disclaimer

PhishGuard provides an automated, indicative assessment for awareness and decision support. It can make mistakes and cannot guarantee that a URL, message, or screenshot is safe or malicious. Do not rely on it as the only security control. Verify unexpected requests through an independently obtained official contact channel.
