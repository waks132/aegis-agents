"""Lightweight token-cost estimation for the spend-cap guardrail.

Prices are cents per 1,000,000 tokens (input, output). They are deliberately
approximate and configurable — the goal is a *safety ceiling*, not billing accuracy.
"""
from __future__ import annotations

# cents per 1M tokens: (input, output)
_PRICES: dict[str, tuple[float, float]] = {
    "claude-opus-4-8": (1500.0, 7500.0),
    "claude-sonnet-4-6": (300.0, 1500.0),
    "claude-haiku-4-5-20251001": (100.0, 500.0),
    "gpt-4o": (250.0, 1000.0),
    "mock-1": (0.0, 0.0),
}

_DEFAULT = (500.0, 1500.0)


def estimate_cost_cents(model: str, input_tokens: int, output_tokens: int) -> float:
    price_in, price_out = _PRICES.get(model, _DEFAULT)
    return (input_tokens * price_in + output_tokens * price_out) / 1_000_000.0
