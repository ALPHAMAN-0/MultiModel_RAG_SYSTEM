"""Speed and cost tracking, kept in memory and shown at GET /metrics."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field


def estimate_cost(input_tokens: int, output_tokens: int, price_in_per_m: float, price_out_per_m: float) -> float:
    """US dollars at the configured price per million tokens (a free tier really costs $0)."""
    return input_tokens / 1e6 * price_in_per_m + output_tokens / 1e6 * price_out_per_m


@dataclass
class Metrics:
    requests: int = 0
    llm_calls: int = 0
    dont_know: int = 0
    errors: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latencies_ms: list[float] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def record(self, *, latency_ms: float, answerable: bool, usage: dict) -> None:
        with self._lock:
            self.requests += 1
            self.dont_know += 0 if answerable else 1
            if usage.get("input_tokens"):
                self.llm_calls += 1
            self.input_tokens += int(usage.get("input_tokens", 0))
            self.output_tokens += int(usage.get("output_tokens", 0))
            self.cost_usd += float(usage.get("cost_usd", 0.0))
            self.latencies_ms.append(latency_ms)
            del self.latencies_ms[:-1000]  # keep the last 1000

    def record_error(self) -> None:
        with self._lock:
            self.errors += 1

    def snapshot(self) -> dict:
        with self._lock:
            lat = sorted(self.latencies_ms)
            pick = lambda q: round(lat[min(len(lat) - 1, int(q * len(lat)))], 1) if lat else 0.0  # noqa: E731
            return {
                "requests": self.requests,
                "llm_calls": self.llm_calls,
                "dont_know_answers": self.dont_know,
                "errors": self.errors,
                "input_tokens": self.input_tokens,
                "output_tokens": self.output_tokens,
                "estimated_cost_usd": round(self.cost_usd, 6),
                "latency_ms": {"p50": pick(0.5), "p95": pick(0.95), "max": round(lat[-1], 1) if lat else 0.0},
            }
