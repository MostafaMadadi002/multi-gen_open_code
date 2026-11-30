"""In-memory key health / cooldown / stats for the proxy."""

from __future__ import annotations

import random
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any


@dataclass
class KeyState:
    label: str
    key: str
    cooldown_until: float = 0.0
    last_error: str = ""
    success: int = 0
    failures: int = 0
    rate_limits: int = 0
    limit_kind: str = ""  # per_minute | daily | unknown | ""
    limit_detail: str = ""
    # Daily quotas are often per-model; keep those separate so lite can still run.
    model_cooldown_until: dict[str, float] = field(default_factory=dict)
    model_limit_kind: dict[str, str] = field(default_factory=dict)

    def healthy(self, model: str | None = None) -> bool:
        now = time.time()
        if now < self.cooldown_until:
            return False
        if model and now < float(self.model_cooldown_until.get(model, 0.0) or 0.0):
            return False
        return True

    def cooldown_remaining(self, model: str | None = None) -> int:
        now = time.time()
        left = max(0.0, self.cooldown_until - now)
        if model:
            left = max(left, max(0.0, float(self.model_cooldown_until.get(model, 0.0) or 0.0) - now))
        return int(left)

    def mark_success(self) -> None:
        self.success += 1
        self.last_error = ""
        # Keep limit_kind visible until next rate-limit for status context.

    def mark_rate_limited(
        self,
        seconds: float,
        detail: str = "",
        *,
        kind: str = "",
        jitter: bool = True,
        model: str | None = None,
    ) -> None:
        self.rate_limits += 1
        self.failures += 1
        factor = random.uniform(0.5, 1.5) if jitter else 1.0
        # Daily: no downward jitter that shortens below requested cool.
        if kind == "daily":
            factor = max(1.0, factor if jitter else 1.0)
        until = time.time() + seconds * factor
        # Per-model cool (daily OR per-minute): keep other models / other keys usable.
        # Example: key#1 hits 5 RPM on gemini-3.8-flash → only that model cools on #1;
        # key#2/#3 still serve 3.8 (combined ~15 RPM across 3 keys).
        if model and kind in ("daily", "per_minute"):
            self.model_cooldown_until[model] = until
            self.model_limit_kind[model] = kind
        else:
            self.cooldown_until = until
        self.last_error = detail or "rate_limited"
        if kind:
            self.limit_kind = kind
        self.limit_detail = detail or self.limit_detail

    def mark_invalid(self, detail: str) -> None:
        self.failures += 1
        self.cooldown_until = time.time() + 3600
        self.last_error = detail

    def mark_error(self, detail: str, cooldown: float = 5.0) -> None:
        self.failures += 1
        self.cooldown_until = time.time() + cooldown
        self.last_error = detail

    def force_cool(self, seconds: float, detail: str = "forced cool") -> None:
        self.cooldown_until = time.time() + seconds
        self.last_error = detail

    def as_public(self) -> dict[str, Any]:
        if not self.healthy():
            status = f"cooling_down({self.cooldown_remaining()}s)"
        elif self.last_error and "invalid" in self.last_error.lower():
            status = "invalid_key"
        elif self.last_error and "thought_signature" in self.last_error:
            status = "tool_call_errors"
        elif self.last_error:
            status = "degraded"
        else:
            status = "healthy"
        model_cd = {
            m: max(0, int(u - time.time()))
            for m, u in self.model_cooldown_until.items()
            if u > time.time()
        }
        return {
            "label": self.label,
            "key": f"…{self.key[-4:]}",
            "status": status,
            "success": self.success,
            "failures": self.failures,
            "rate_limits": self.rate_limits,
            "last_error": self.last_error[:200],
            "limit_kind": self.limit_kind,
            "limit_detail": self.limit_detail[:200],
            "cooldown_remaining_s": self.cooldown_remaining(),
            "model_cooldowns_s": model_cd,
        }


@dataclass
class ProxyStats:
    lock: threading.Lock = field(default_factory=threading.Lock)
    gemini_keys: list[KeyState] = field(default_factory=list)
    rr_index: int = 0
    requests: int = 0
    ok: int = 0
    fail: int = 0
    last_switch: str = ""
    by_model: dict[str, int] = field(default_factory=dict)
    by_key: dict[str, int] = field(default_factory=dict)
    # tier -> {"calls": n, "downgraded": n, "to": {model: n}}
    tier_stats: dict[str, dict[str, Any]] = field(default_factory=dict)
    _recent: deque = field(default_factory=lambda: deque(maxlen=200))

    def set_gemini_keys(self, keys: list[str]) -> None:
        with self.lock:
            self.gemini_keys = [
                KeyState(label=f"gemini#{i+1}", key=k) for i, k in enumerate(keys)
            ]
            self.rr_index = 0

    def force_cool_all(self, seconds: float, detail: str = "forced cool (test)") -> None:
        with self.lock:
            for k in self.gemini_keys:
                k.force_cool(seconds, detail)

    def pick_gemini(self, model: str | None = None) -> KeyState | None:
        """Return a healthy key for model, or None if all keys are cooling (no HTTP)."""
        with self.lock:
            if not self.gemini_keys:
                return None
            n = len(self.gemini_keys)
            for _ in range(n):
                ks = self.gemini_keys[self.rr_index % n]
                self.rr_index = (self.rr_index + 1) % n
                if ks.healthy(model):
                    return ks
            # Do NOT return an unhealthy key — caller must skip (no request).
            return None

    def model_limit_kinds(self, model: str | None = None) -> set[str]:
        with self.lock:
            kinds: set[str] = set()
            for k in self.gemini_keys:
                if model and k.model_limit_kind.get(model):
                    kinds.add(str(k.model_limit_kind[model]))
                if k.limit_kind:
                    kinds.add(str(k.limit_kind))
            return kinds

    def any_gemini_healthy(self, model: str | None = None) -> bool:
        with self.lock:
            return any(k.healthy(model) for k in self.gemini_keys)

    def min_gemini_cooldown(self, model: str | None = None) -> int:
        with self.lock:
            if not self.gemini_keys:
                return 0
            return min(k.cooldown_remaining(model) for k in self.gemini_keys)

    def record_call(
        self,
        *,
        key: str,
        model: str,
        status: int,
        error: str = "",
        logical: str = "",
        upstream: str = "",
        latency_ms: float | None = None,
        wait_ms: float | None = None,
        client_stream: bool | None = None,
        forced_nonstream: bool | None = None,
        downgraded: bool = False,
        preferred_model: str = "",
        limit_kind: str = "",
    ) -> None:
        with self.lock:
            entry: dict[str, Any] = {
                "ts": time.time(),
                "key": key,
                "model": model,
                "upstream_model": model,
                "logical": logical,
                "upstream": upstream,
                "status": status,
                "error": error[:500],
                "downgraded": bool(downgraded),
                "preferred_model": preferred_model,
                "limit_kind": limit_kind,
            }
            if latency_ms is not None:
                entry["latency_ms"] = round(float(latency_ms), 1)
            if wait_ms is not None:
                entry["wait_ms"] = round(float(wait_ms), 1)
            if client_stream is not None:
                entry["client_stream"] = bool(client_stream)
            if forced_nonstream is not None:
                entry["forced_nonstream"] = bool(forced_nonstream)
            self._recent.append(entry)
            self.by_model[model] = self.by_model.get(model, 0) + 1
            self.by_key[key] = self.by_key.get(key, 0) + 1
            if 200 <= status < 400:
                self.ok += 1
                if logical:
                    ts = self.tier_stats.setdefault(
                        logical, {"calls": 0, "downgraded": 0, "to": {}}
                    )
                    ts["calls"] = int(ts["calls"]) + 1
                    if downgraded:
                        ts["downgraded"] = int(ts["downgraded"]) + 1
                        to = ts.setdefault("to", {})
                        to[model] = int(to.get(model, 0)) + 1
            else:
                self.fail += 1

    def recent_calls(self, n: int = 20) -> list[dict[str, Any]]:
        with self.lock:
            items = list(self._recent)
        return items[-n:]

    @property
    def cooldowns(self) -> dict[str, float]:
        with self.lock:
            return {k.label: k.cooldown_until for k in self.gemini_keys}

    def public(self) -> dict[str, Any]:
        with self.lock:
            return {
                "requests": self.requests,
                "ok": self.ok,
                "fail": self.fail,
                "last_switch": self.last_switch,
                "keys": [k.as_public() for k in self.gemini_keys],
                "tier_stats": {k: dict(v) for k, v in self.tier_stats.items()},
            }


STATS = ProxyStats()
