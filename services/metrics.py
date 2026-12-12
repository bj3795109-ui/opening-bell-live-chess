"""Tiny in-process metrics (counters + latency reservoirs). Exposed at /api/metrics."""
from __future__ import annotations

from collections import Counter, deque

COUNTERS: Counter = Counter()
_LAT: dict[str, deque] = {}
RECENT_ERRORS: deque = deque(maxlen=5)
REJECTS: deque = deque(maxlen=25)


def reset() -> None:
    COUNTERS.clear()
    _LAT.clear()
    RECENT_ERRORS.clear()
    REJECTS.clear()


def inc(name: str, n: int = 1) -> None:
    COUNTERS[name] += n


def observe(name: str, ms: float) -> None:
    _LAT.setdefault(name, deque(maxlen=1000)).append(ms)


def _pct(values: list[float], p: float) -> float | None:
    if not values:
        return None
    values = sorted(values)
    return round(values[min(len(values) - 1, int(p * len(values)))], 1)


def snapshot() -> dict:
    c = COUNTERS
    asked = c["llm_calls"]
    moves = c["moves_total"]
    return {
        "counters": dict(c),
        "recent_errors": list(RECENT_ERRORS),
        "rejected_samples": list(REJECTS),
        "latency_ms": {k: {"p50": _pct(list(v), .5), "p95": _pct(list(v), .95), "n": len(v)} for k, v in _LAT.items()},
        "rates": {
            "llm_call_rate": round(c["llm_attempts"] / moves, 3) if moves else None,
            "first_draft_pass_rate": round(c["llm_first_pass"] / asked, 3) if asked else None,
            "fallback_rate": round(c["llm_fallback"] / asked, 3) if asked else None,
            "commentary_cache_hit_rate": round(c["commentary_cache_hit"] / moves, 3) if moves else None,
        },
    }