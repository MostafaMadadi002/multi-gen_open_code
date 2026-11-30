"""User-entered provider limits (config.yaml + agent/route_limits.yaml)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from agent.settings import CONFIG_PATH, ROOT, load_config

LIMITS_PATH = ROOT / "route_limits.yaml"


def _load_sidecar() -> dict[str, Any]:
    if not LIMITS_PATH.is_file():
        return {}
    data = yaml.safe_load(LIMITS_PATH.read_text(encoding="utf-8")) or {}
    return dict(data.get("limits") or data or {})


def get_limits() -> dict[str, Any]:
    cfg = load_config() or {}
    merged = dict(cfg.get("limits") or {})
    merged.update(_load_sidecar())
    return merged


def set_route_limits(route: str, *, rpd: int | None = None, rpm: int | None = None) -> dict[str, Any]:
    route = (route or "").strip()
    if not route:
        raise ValueError("route is required")
    if rpd is None and rpm is None:
        raise ValueError("provide --rpd and/or --rpm")
    limits = get_limits()
    entry = dict(limits.get(route) or {})
    if rpd is not None:
        entry["rpd"] = int(rpd)
    if rpm is not None:
        entry["rpm"] = int(rpm)
    limits[route] = entry
    # Persist to sidecar so config.yaml comments/layout stay intact.
    LIMITS_PATH.write_text(
        yaml.safe_dump({"limits": limits}, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    # Also mirror into config.yaml['limits'] in-memory expectation: keep sidecar authoritative.
    return entry


def match_limit(route: str, limits: dict[str, Any] | None = None) -> tuple[str | None, dict[str, Any] | None]:
    """Match only exact route keys (or exact equality ignoring trivial whitespace).

    Do not bleed one key's limit onto sibling keys (e.g. gemini#1 → gemini#2).
    """
    limits = limits if limits is not None else get_limits()
    route = (route or "").strip()
    if route in limits:
        return route, dict(limits[route] or {})
    for key, val in limits.items():
        if str(key).strip() == route:
            return key, dict(val or {})
    return None, None
