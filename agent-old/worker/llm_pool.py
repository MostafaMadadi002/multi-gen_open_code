"""Round-robin Gemini API keys and per-role LLM factory."""

from __future__ import annotations

from itertools import cycle
from threading import Lock
from typing import Any, Iterator

from crewai import LLM

from worker.config import (
    collect_gemini_keys,
    openrouter_api_key,
    role_settings,
)


class GeminiKeyPool:
    """Distribute multiple Gemini keys across agents to reduce rate limits."""

    def __init__(self, keys: list[str] | None = None) -> None:
        self._keys = keys if keys is not None else collect_gemini_keys()
        if not self._keys:
            raise RuntimeError(
                "No Gemini API keys found. Set GEMINI_API_KEY_1 (and optionally "
                "_2, _3, ...) in .env — see .env.example."
            )
        self._cycle: Iterator[str] = cycle(self._keys)
        self._lock = Lock()
        self._index = 0

    @property
    def size(self) -> int:
        return len(self._keys)

    def next_key(self) -> str:
        with self._lock:
            key = next(self._cycle)
            self._index = (self._index + 1) % len(self._keys)
            return key

    def key_for_slot(self, slot: int) -> str:
        return self._keys[slot % len(self._keys)]

    def mask_for_slot(self, slot: int) -> str:
        key = self.key_for_slot(slot)
        if len(key) <= 10:
            return "***"
        return f"{key[:6]}…{key[-4:]}"


_ROLE_SLOTS = {
    "project_manager": 0,
    "developer": 1,
    "researcher": 2,
    "marketing": 3,
    "reviewer": 4,
}


def build_llm(
    role: str,
    pool: GeminiKeyPool | None = None,
    *,
    use_openrouter: bool = False,
) -> LLM:
    """Create a CrewAI LLM bound to a dedicated key for the role."""
    pool = pool or GeminiKeyPool()
    settings = role_settings(role)
    slot = _ROLE_SLOTS.get(role, 0)
    provider = "openrouter" if use_openrouter else settings.get("provider", "gemini")
    model = settings["model"]
    temperature = float(settings.get("temperature", 0.3))

    if provider == "openrouter":
        or_key = openrouter_api_key()
        if not or_key:
            raise RuntimeError("OPENROUTER_API_KEY missing in .env")
        if not model.startswith("openrouter/"):
            # Map gemini/* → openrouter google path when forced
            bare = model.split("/", 1)[-1]
            model = f"openrouter/google/{bare}"
        return LLM(model=model, api_key=or_key, temperature=temperature)

    api_key = pool.key_for_slot(slot)
    return LLM(model=model, api_key=api_key, temperature=temperature)


def llm_for_roles(
    roles: list[str], pool: GeminiKeyPool | None = None
) -> dict[str, LLM]:
    pool = pool or GeminiKeyPool()
    return {role: build_llm(role, pool) for role in roles}


def role_assignments(
    roles: list[str], pool: GeminiKeyPool | None = None
) -> list[dict[str, Any]]:
    """Describe which model + key slot each role uses (for UI / meta)."""
    pool = pool or GeminiKeyPool()
    rows: list[dict[str, Any]] = []
    for role in roles:
        settings = role_settings(role)
        slot = _ROLE_SLOTS.get(role, 0)
        rows.append(
            {
                "role": role,
                "model": settings["model"],
                "tier": settings.get("tier"),
                "temperature": settings.get("temperature"),
                "note": settings.get("note"),
                "key_slot": slot % pool.size,
                "key_mask": pool.mask_for_slot(slot),
            }
        )
    return rows
