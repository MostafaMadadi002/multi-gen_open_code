"""FastAPI console: OpenCode client + proxy health + run replay."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from agent.console.runner import (
    abort_run,
    approve_and_start,
    create_pending_run,
    deny_run,
)
from agent.console.store import list_events, list_runs, read_meta, run_dir
from agent.doctor import DOCTOR_PATH, load_doctor_report
from agent.settings import load_config

app = FastAPI(title="agent-console", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173", "http://127.0.0.1:8788"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class StartBody(BaseModel):
    prompt: str
    project_dir: str = Field(default="")
    model: str | None = None
    mode: str = "coding"


@app.get("/api/health")
def api_health() -> dict[str, Any]:
    cfg = load_config()
    proxy = cfg.get("proxy") or {}
    host = proxy.get("host", "127.0.0.1")
    port = int(proxy.get("port", 8787))
    proxy_health: dict[str, Any] = {"ok": False}
    try:
        r = httpx.get(f"http://{host}:{port}/health", timeout=3.0)
        proxy_health = r.json()
    except Exception as exc:  # noqa: BLE001
        proxy_health = {"ok": False, "error": str(exc)}
    return {
        "ok": True,
        "opencode_pin": (cfg.get("opencode") or {}).get("version_pin"),
        "default_model": cfg.get("default_model"),
        "proxy": proxy_health,
        "doctor_path": str(DOCTOR_PATH),
        "doctor": load_doctor_report(),
    }


@app.get("/api/runs")
def api_runs() -> list[dict[str, Any]]:
    return list_runs()


@app.get("/api/runs/{run_id}")
def api_run(run_id: str) -> dict[str, Any]:
    meta = read_meta(run_id)
    if not meta:
        raise HTTPException(404, "run not found")
    events = list_events(run_id)
    if meta.get("status") in ("finished", "error", "denied", "aborted") and not events:
        raise HTTPException(500, "replay empty — events.jsonl missing (invariant violated)")
    return {"meta": meta, "events": events, "event_count": len(events)}


@app.get("/api/runs/{run_id}/events")
def api_events(run_id: str) -> list[dict[str, Any]]:
    events = list_events(run_id)
    if not events and read_meta(run_id):
        # unfinished runs may have few events; finished must not be empty
        meta = read_meta(run_id)
        if meta.get("status") == "finished":
            raise HTTPException(500, "replay empty")
    return events


@app.post("/api/runs")
def api_start(body: StartBody) -> dict[str, Any]:
    project = body.project_dir.strip() or str(Path.cwd())
    if not Path(project).exists():
        raise HTTPException(400, f"project_dir not found: {project}")
    meta = create_pending_run(
        prompt=body.prompt,
        project_dir=project,
        model=body.model,
        mode=body.mode,
    )
    return meta


@app.post("/api/runs/{run_id}/approve")
def api_approve(run_id: str) -> dict[str, Any]:
    try:
        return approve_and_start(run_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.post("/api/runs/{run_id}/deny")
def api_deny(run_id: str) -> dict[str, Any]:
    return deny_run(run_id)


@app.post("/api/runs/{run_id}/abort")
def api_abort(run_id: str) -> dict[str, Any]:
    abort_run(run_id)
    return {"ok": True}


@app.get("/api/runs/{run_id}/stream")
async def api_stream(run_id: str) -> StreamingResponse:
    """SSE: poll events.jsonl for new lines (simple, reliable on Windows)."""

    async def gen():
        seen = 0
        idle = 0
        while idle < 600:
            events = list_events(run_id)
            if len(events) > seen:
                for ev in events[seen:]:
                    yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
                seen = len(events)
                idle = 0
            meta = read_meta(run_id)
            if meta.get("status") in ("finished", "error", "denied", "aborted") and seen >= len(
                events
            ):
                yield f"data: {json.dumps({'kind': 'stream_end', 'status': meta.get('status')})}\n\n"
                break
            await asyncio.sleep(0.5)
            idle += 1

    return StreamingResponse(gen(), media_type="text/event-stream")


@app.get("/api/examples")
def api_examples() -> list[dict[str, str]]:
    return [
        {
            "title": "CSV totals",
            "prompt": "Create totals.py that sums sample.csv amounts and a pytest that asserts 40. Make tests pass.",
        },
        {
            "title": "Hello HTML",
            "prompt": "Create a single index.html dark page titled Pulse with one button that increments a counter.",
        },
        {
            "title": "README",
            "prompt": "Write a short README.md describing this folder in English and Persian (both).",
        },
    ]


def main() -> None:
    import uvicorn

    cfg = load_config().get("console") or {}
    uvicorn.run(
        "agent.console.app:app",
        host="127.0.0.1",
        port=int(cfg.get("port", 8788)),
        reload=False,
        log_level="info",
    )


if __name__ == "__main__":
    main()
