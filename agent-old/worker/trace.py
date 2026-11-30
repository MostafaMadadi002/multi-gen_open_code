"""Collect who-did-what timeline during a crew run."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clip(text: Any, limit: int = 4000) -> str:
    s = str(text) if text is not None else ""
    if len(s) <= limit:
        return s
    return s[: limit - 20] + "\n…[truncated]"


@dataclass
class TraceEvent:
    kind: str
    at: str
    agent: str = ""
    task: str = ""
    model: str = ""
    detail: str = ""
    output: str = ""


@dataclass
class RunTracer:
    """Thread-friendly event log written to timeline.json."""

    run_dir: Path
    role_models: dict[str, str] = field(default_factory=dict)
    events: list[TraceEvent] = field(default_factory=list)
    _listeners: list[Callable[[TraceEvent], None]] = field(default_factory=list)

    def on_event(self, listener: Callable[[TraceEvent], None]) -> None:
        self._listeners.append(listener)

    def _emit(self, event: TraceEvent) -> None:
        self.events.append(event)
        self.persist()
        for listener in self._listeners:
            try:
                listener(event)
            except Exception:  # noqa: BLE001 — UI listeners must not break run
                pass

    def log(
        self,
        kind: str,
        *,
        agent: str = "",
        task: str = "",
        model: str = "",
        detail: str = "",
        output: str = "",
    ) -> None:
        self._emit(
            TraceEvent(
                kind=kind,
                at=_now(),
                agent=agent,
                task=task,
                model=model or self.role_models.get(agent, ""),
                detail=detail,
                output=_clip(output),
            )
        )

    def persist(self) -> None:
        path = self.run_dir / "timeline.json"
        payload = [asdict(e) for e in self.events]
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def task_callback(self, task_output: Any) -> None:
        agent_role = ""
        description = ""
        raw = ""
        try:
            agent_role = getattr(getattr(task_output, "agent", None), "role", "") or ""
            if not agent_role:
                agent_role = str(getattr(task_output, "agent", "") or "")
            description = str(getattr(task_output, "description", "") or "")[:200]
            raw = getattr(task_output, "raw", None) or getattr(task_output, "output", None) or task_output
        except Exception:  # noqa: BLE001
            raw = task_output
        model = ""
        for key, value in self.role_models.items():
            if key.lower() in agent_role.lower() or agent_role.lower() in key.lower():
                model = value
                break
        self.log(
            "task_done",
            agent=agent_role or "unknown",
            task=description,
            model=model,
            detail="Task completed",
            output=raw,
        )

    def step_callback(self, step_output: Any) -> None:
        text = _clip(step_output, 1500)
        self.log(
            "step",
            agent="",
            detail="Agent step",
            output=text,
        )
