"""Append every proxy upstream attempt to .agent/proxy_attempts.jsonl."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agent.settings import ROOT

ATTEMPTS_PATH = ROOT / ".agent" / "proxy_attempts.jsonl"


def log_attempt(
    *,
    tier: str,
    upstream_model: str = "",
    key_label: str = "",
    status: str | int = "",
    ms: float | int | None = None,
    downgraded: bool = False,
    session_id: str | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    ATTEMPTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    row: dict[str, Any] = {
        "time": datetime.now(timezone.utc).isoformat(),
        "tier": tier,
        "upstream_model": upstream_model,
        "key_label": key_label,
        "status": status,
        "ms": round(float(ms), 1) if ms is not None else None,
        "downgraded": bool(downgraded),
        "session_id": session_id or None,
    }
    if extra:
        row.update(extra)
    with ATTEMPTS_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def read_attempts_since(since_iso: str) -> list[dict[str, Any]]:
    """Return attempts with time >= since_iso (ISO-8601)."""
    if not ATTEMPTS_PATH.exists():
        return []
    # Normalize: accept Z or offset
    since = since_iso.strip()
    if since.endswith("Z"):
        since = since[:-1] + "+00:00"
    try:
        since_dt = datetime.fromisoformat(since)
        if since_dt.tzinfo is None:
            since_dt = since_dt.replace(tzinfo=timezone.utc)
    except ValueError:
        since_dt = None
    out: list[dict[str, Any]] = []
    for line in ATTEMPTS_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        t = str(row.get("time") or "")
        if since_dt is None:
            if t >= since_iso:
                out.append(row)
            continue
        try:
            tt = t[:-1] + "+00:00" if t.endswith("Z") else t
            row_dt = datetime.fromisoformat(tt)
            if row_dt.tzinfo is None:
                row_dt = row_dt.replace(tzinfo=timezone.utc)
            if row_dt >= since_dt:
                out.append(row)
        except ValueError:
            if t >= since_iso:
                out.append(row)
    return out
