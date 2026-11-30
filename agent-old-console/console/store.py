"""Persist and replay run events under .agent/runs/<id>/."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agent.settings import ROOT

RUNS_DIR = ROOT / ".agent" / "runs"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_run_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6]


def run_dir(run_id: str) -> Path:
    path = RUNS_DIR / run_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_meta(run_id: str, meta: dict[str, Any]) -> None:
    path = run_dir(run_id) / "meta.json"
    path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


def read_meta(run_id: str) -> dict[str, Any]:
    path = run_dir(run_id) / "meta.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def append_event(run_id: str, event: dict[str, Any]) -> dict[str, Any]:
    if "at" not in event:
        event = {**event, "at": _now()}
    if "n" not in event:
        # assign sequential step number
        existing = list_events(run_id)
        event = {**event, "n": len(existing) + 1}
    path = run_dir(run_id) / "events.jsonl"
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, ensure_ascii=False) + "\n")
    return event


def list_events(run_id: str) -> list[dict[str, Any]]:
    path = run_dir(run_id) / "events.jsonl"
    if not path.exists():
        return []
    events: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events


def list_runs() -> list[dict[str, Any]]:
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    for d in sorted(RUNS_DIR.iterdir(), reverse=True):
        if not d.is_dir():
            continue
        meta = read_meta(d.name)
        events = list_events(d.name)
        rows.append(
            {
                "id": d.name,
                "meta": meta,
                "event_count": len(events),
                "has_events": len(events) > 0,
            }
        )
    return rows
