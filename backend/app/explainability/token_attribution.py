"""Token-level Integrated Gradients attribution for fine-tuned DistilBERT."""

from __future__ import annotations

import threading
from typing import Any

from ..schemas.contracts import TokenAttributionItem


class MessageTokenExplainer:
    def __init__(self, adapter: Any) -> None:
        self._adapter = adapter
        self._lock = threading.Lock()

    def explain(self, text: str, max_words: int = 120) -> tuple[str, list[TokenAttributionItem]]:
        """Return (status, word_attributions). Uses Captum LayerIntegratedGradients when available."""
        if not self._adapter.available or self._adapter.model is None or self._adapter.tokenizer is None:
            return "unavailable", []

        try:
            import torch
            from captum.attr import LayerIntegratedGradients

            model = self._adapter.model
            tokenizer = self._adapter.tokenizer
            device = self._adapter.device
            temp = max(float(getattr(self._adapter, "temperature", 1.0)), 1e-4)

            def forward_func(input_ids, attention_mask):
                logits = model(input_ids=input_ids, attention_mask=attention_mask).logits / temp
                return torch.softmax(logits, dim=-1)[:, 1]

            with self._lock:
                enc = tokenizer(
                    text,
                    truncation=True,
                    max_length=min(int(self._adapter.max_length), 192),
                    return_tensors="pt",
                )
                input_ids = enc["input_ids"].to(device)
                attention_mask = enc["attention_mask"].to(device)
                pad_id = tokenizer.pad_token_id if tokenizer.pad_token_id is not None else 0
                baseline_ids = torch.full_like(input_ids, pad_id)
                # Preserve [CLS] and [SEP] tokens in the baseline.
                baseline_ids[:, 0] = input_ids[:, 0]
                baseline_ids[:, -1] = input_ids[:, -1]

                lig = LayerIntegratedGradients(forward_func, model.distilbert.embeddings)
                attrs = lig.attribute(
                    inputs=input_ids,
                    baselines=baseline_ids,
                    additional_forward_args=(attention_mask,),
                    n_steps=16,
                    internal_batch_size=8,
                )
                # Sum across embedding dimension and normalize to [-1, 1].
                scores = attrs.sum(dim=-1).squeeze(0).detach().float().cpu().numpy()
                tokens = tokenizer.convert_ids_to_tokens(input_ids.squeeze(0).cpu().tolist())

            # Merge WordPiece subword tokens ('##...') into human-readable words.
            words: list[dict[str, Any]] = []
            special = {"[CLS]", "[SEP]", "[PAD]", "[UNK]"}
            for tok, sc in zip(tokens, scores):
                if tok in special:
                    continue
                if tok.startswith("##") and words:
                    words[-1]["token"] += tok[2:]
                    words[-1]["raw_score"] += float(sc)
                else:
                    words.append({"token": tok, "raw_score": float(sc)})

            max_abs = max((abs(w["raw_score"]) for w in words), default=0.0)
            items: list[TokenAttributionItem] = []
            for w in words[:max_words]:
                norm = (w["raw_score"] / max_abs) if max_abs > 1e-8 else 0.0
                if norm >= 0.12:
                    direction = "increases_risk"
                elif norm <= -0.12:
                    direction = "decreases_risk"
                else:
                    direction = "neutral"
                items.append(
                    TokenAttributionItem(
                        token=w["token"],
                        score=round(float(norm), 3),
                        direction=direction,
                    )
                )
            return "completed", items
        except Exception:
            return "unavailable", []
