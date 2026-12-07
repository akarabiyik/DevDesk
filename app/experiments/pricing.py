from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import dataclass

from ..llm.openai_client import TokenUsage


@dataclass(frozen=True)
class Pricing:
    """1 milyon token başına fiyatlar; değerler ortam değişkenlerinden okunur."""

    input_per_million: float | None = None
    cached_input_per_million: float | None = None
    output_per_million: float | None = None
    currency: str = "USD"

    @classmethod
    def from_env(cls) -> "Pricing":
        return cls(
            input_per_million=_env_float("OPENAI_INPUT_PRICE_PER_1M"),
            cached_input_per_million=_env_float("OPENAI_CACHED_INPUT_PRICE_PER_1M"),
            output_per_million=_env_float("OPENAI_OUTPUT_PRICE_PER_1M"),
            currency=os.environ.get("OPENAI_PRICE_CURRENCY", "USD").strip() or "USD",
        )

    @property
    def configured(self) -> bool:
        return self.input_per_million is not None and self.output_per_million is not None


@dataclass(frozen=True)
class CostEstimate:
    total: float | None
    input_cost: float | None
    cached_input_cost: float | None
    output_cost: float | None
    currency: str
    note: str | None = None


def estimate_cost(usage: TokenUsage | None, pricing: Pricing) -> CostEstimate:
    """Tek bir çağrının maliyeti.

    Ölçüm eksikse sonuç sıfır değil, None (bilinmiyor) olur.
    """
    if usage is None:
        return CostEstimate(None, None, None, None, pricing.currency, "Token kullanımı bilinmiyor.")
    if pricing.input_per_million is None or pricing.output_per_million is None:
        return CostEstimate(
            None,
            None,
            None,
            None,
            pricing.currency,
            "Giriş/çıkış token fiyatı yapılandırılmadı.",
        )

    cached = usage.cached_input_tokens
    if cached is not None and cached > usage.prompt_tokens:
        return CostEstimate(
            None,
            None,
            None,
            None,
            pricing.currency,
            "Önbellekli giriş tokenı, toplam giriş tokenından büyük.",
        )

    note = None
    if cached is None:
        regular_input = usage.prompt_tokens
        cached_cost = None
        note = (
            "Önbellekli giriş tokenı sağlayıcı tarafından bildirilmedi; "
            "tüm giriş normal fiyatla hesaplandı."
        )
    elif cached > 0 and pricing.cached_input_per_million is None:
        return CostEstimate(
            None,
            None,
            None,
            None,
            pricing.currency,
            "Önbellekli giriş token fiyatı yapılandırılmadı.",
        )
    else:
        regular_input = usage.prompt_tokens - cached
        cached_cost = cached * (pricing.cached_input_per_million or 0.0) / 1_000_000

    input_cost = regular_input * pricing.input_per_million / 1_000_000
    output_cost = usage.completion_tokens * pricing.output_per_million / 1_000_000
    total = input_cost + (cached_cost or 0.0) + output_cost
    return CostEstimate(total, input_cost, cached_cost, output_cost, pricing.currency, note)


def estimate_calls_cost(calls: Sequence, pricing: Pricing) -> CostEstimate:
    """Birden fazla çağrının toplam maliyeti; herhangi biri bilinmiyorsa None."""
    if not calls:
        return CostEstimate(
            None,
            None,
            None,
            None,
            pricing.currency,
            "API çağrısı kaydı yok.",
        )
    estimates = [estimate_cost(call.usage, pricing) for call in calls]
    if any(estimate.total is None for estimate in estimates):
        notes = []
        for estimate in estimates:
            if estimate.total is None and estimate.note and estimate.note not in notes:
                notes.append(estimate.note)
        return CostEstimate(
            None,
            None,
            None,
            None,
            pricing.currency,
            "; ".join(notes) or "Bazı çağrıların maliyeti bilinmiyor.",
        )
    return CostEstimate(
        total=sum(estimate.total for estimate in estimates if estimate.total is not None),
        input_cost=sum(estimate.input_cost for estimate in estimates if estimate.input_cost is not None),
        cached_input_cost=(
            None
            if any(estimate.cached_input_cost is None for estimate in estimates)
            else sum(estimate.cached_input_cost for estimate in estimates if estimate.cached_input_cost is not None)
        ),
        output_cost=sum(estimate.output_cost for estimate in estimates if estimate.output_cost is not None),
        currency=pricing.currency,
    )


def _env_float(name: str) -> float | None:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError(f"{name} sayı olmalı, alınan: {raw!r}") from exc
    if value < 0:
        raise ValueError(f"{name} negatif olamaz: {value}")
    return value
