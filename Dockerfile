# Stage 1: Build the React + TypeScript frontend
FROM node:20-alpine AS frontend-builder
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Full-stack FastAPI + ML + built frontend on one port
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DISABLE_MODEL_SOURCE_CHECK=True \
    FLAGS_use_mkldnn=0 \
    PORT=7860

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 libglib2.0-0 libgl1 libsm6 libxext6 libxrender1 && \
    rm -rf /var/lib/apt/lists/*

# Non-root user (UID 1000) required by Hugging Face Spaces and good container hygiene.
RUN useradd -m -u 1000 user
ENV HOME=/home/user \
    PATH="/home/user/.local/bin:$PATH" \
    PADDLEX_HOME=/home/user/.paddlex \
    HF_HOME=/home/user/.cache/huggingface

WORKDIR /app

# Install CPU-only PyTorch first to keep the container image lean.
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu

COPY requirements-deploy.txt .
RUN pip install --no-cache-dir -r requirements-deploy.txt

COPY backend ./backend
COPY Trained_Models ./Trained_Models
COPY --from=frontend-builder /build/frontend/dist ./frontend/dist

# Guard against deploying a tiny Git LFS pointer instead of real DistilBERT weights.
RUN python -c "from pathlib import Path; p=Path('Trained_Models/message_distilbert/model/model.safetensors'); assert p.exists() and p.stat().st_size > 100_000_000, f'model.safetensors is missing or an LFS pointer ({p.stat().st_size if p.exists() else 0} bytes).'"

RUN mkdir -p /app/backend/data /home/user/.paddlex /home/user/.cache/huggingface && \
    chown -R user:user /app /home/user

USER user

EXPOSE 7860
CMD ["sh", "-c", "uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port ${PORT:-7860}"]
