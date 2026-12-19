"""PaddleOCR screenshot extraction service with in-memory processing."""

from __future__ import annotations

import importlib.util
import io
import os
import threading
from typing import Any

import numpy as np
from PIL import Image

from ..schemas.contracts import OcrDetail
from ..security.upload_validator import ValidatedImage

# Suppress verbose Paddle startup banners, network model-hoster checks, and Windows oneDNN PIR bug.
os.environ.setdefault("DISABLE_MODEL_SOURCE_CHECK", "True")
os.environ.setdefault("FLAGS_use_mkldnn", "0")


class OcrService:
    def __init__(self) -> None:
        self._ocr = None
        self._lock = threading.Lock()
        self._init_error: str | None = None
        self._pkg_installed = importlib.util.find_spec("paddleocr") is not None

    @property
    def is_installed(self) -> bool:
        return self._pkg_installed

    @property
    def is_ready(self) -> bool:
        return self._ocr is not None

    def _ensure_engine(self):
        if self._ocr is not None:
            return self._ocr
        if not self._pkg_installed:
            self._init_error = "PaddleOCR is not installed in the backend environment."
            return None
        with self._lock:
            if self._ocr is not None:
                return self._ocr
            try:
                from paddleocr import PaddleOCR

                # Handle both PaddleOCR 3.x (disable mkldnn for Windows PIR stability) and 2.x cleanly.
                try:
                    self._ocr = PaddleOCR(
                        use_doc_orientation_classify=False,
                        use_doc_unwarping=False,
                        use_textline_orientation=False,
                        lang="en",
                        enable_mkldnn=False,
                    )
                except (TypeError, ValueError):
                    self._ocr = PaddleOCR(use_angle_cls=True, lang="en", show_log=False)
                return self._ocr
            except Exception as exc:
                self._init_error = f"PaddleOCR initialization failed: {type(exc).__name__}"
                return None

    def extract_text(self, validated: ValidatedImage) -> OcrDetail:
        engine = self._ensure_engine()
        if engine is None:
            return OcrDetail(
                status="unavailable",
                engine="PaddleOCR",
                image_width=validated.width,
                image_height=validated.height,
                image_deleted=True,
                error_message=self._init_error or "OCR engine is unavailable.",
            )

        arr = None
        try:
            with Image.open(io.BytesIO(validated.raw_bytes)) as img:
                rgb = img.convert("RGB")
                arr = np.asarray(rgb)

            with self._lock:
                # PaddleOCR 3.x uses .predict(), 2.x uses .ocr()
                if hasattr(engine, "predict"):
                    try:
                        raw_result = engine.predict(arr)
                    except Exception:
                        raw_result = engine.ocr(arr)
                else:
                    raw_result = engine.ocr(arr, cls=True)

            lines: list[dict[str, Any]] = []
            confs: list[float] = []

            if raw_result:
                # Parse PaddleOCR 3.x dict-like OCRResult output
                first = raw_result[0] if isinstance(raw_result, list) else raw_result
                if isinstance(first, dict) or (hasattr(first, "get") and "rec_texts" in first):
                    texts = first.get("rec_texts", []) or []
                    scores = first.get("rec_scores", []) or []
                    for i, txt in enumerate(texts):
                        t = str(txt).strip()
                        if not t:
                            continue
                        sc = float(scores[i]) if i < len(scores) else 0.0
                        lines.append({"text": t, "confidence": round(sc, 4)})
                        confs.append(sc)
                elif isinstance(first, list):
                    # Parse PaddleOCR 2.x nested list output: [[bbox, (text, conf)], ...]
                    for item in first:
                        if not item or len(item) < 2:
                            continue
                        text_conf = item[1]
                        if isinstance(text_conf, (list, tuple)) and len(text_conf) >= 2:
                            t = str(text_conf[0]).strip()
                            sc = float(text_conf[1])
                            if t:
                                lines.append({"text": t, "confidence": round(sc, 4)})
                                confs.append(sc)

            extracted = "\n".join(l["text"] for l in lines).strip()
            avg_conf = round(float(np.mean(confs)), 4) if confs else None

            return OcrDetail(
                status="completed",
                engine="PaddleOCR",
                extracted_text=extracted,
                avg_confidence=avg_conf,
                line_count=len(lines),
                lines=lines,
                image_width=validated.width,
                image_height=validated.height,
                image_deleted=True,
            )
        except Exception as exc:
            return OcrDetail(
                status="failed",
                engine="PaddleOCR",
                image_width=validated.width,
                image_height=validated.height,
                image_deleted=True,
                error_message=f"OCR processing failed: {type(exc).__name__}",
            )
        finally:
            # Ensure decoded image array is immediately discarded.
            arr = None
