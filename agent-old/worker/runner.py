"""Shared run orchestration for CLI and UI."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from worker.config import collect_gemini_keys, load_environment, openrouter_api_key, workspace_path
from worker.crews import build_coding_crew, build_freelance_crew, build_research_crew
from worker.llm_pool import GeminiKeyPool
from worker.router import detect_mode
from worker.trace import RunTracer


@dataclass
class RunResult:
    ok: bool
    mode: str
    run_id: str
    run_dir: Path
    result_text: str
    error: str | None = None
    timeline: list[dict[str, Any]] | None = None


def _run_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _build_crew(mode: str, prompt: str, run_dir: Path, pool: GeminiKeyPool, tracer: RunTracer):
    if mode == "coding":
        return build_coding_crew(prompt, run_dir, pool=pool, tracer=tracer)
    if mode == "research":
        return build_research_crew(prompt, run_dir, pool=pool, tracer=tracer)
    if mode == "freelance":
        return build_freelance_crew(prompt, run_dir, pool=pool, tracer=tracer)
    raise ValueError(f"Unsupported mode: {mode}")


def list_run_files(run_dir: Path) -> list[dict[str, str]]:
    files = []
    if not run_dir.exists():
        return files
    for path in sorted(run_dir.rglob("*")):
        if path.is_file():
            files.append(
                {
                    "path": path.relative_to(run_dir).as_posix(),
                    "abs": str(path),
                    "size": str(path.stat().st_size),
                }
            )
    return files


def run_worker(
    prompt: str,
    mode: str = "auto",
    *,
    on_event: Callable[[Any], None] | None = None,
) -> RunResult:
    load_environment()
    keys = collect_gemini_keys()
    if not keys:
        return RunResult(
            ok=False,
            mode=mode,
            run_id="",
            run_dir=workspace_path(),
            result_text="",
            error="No Gemini API keys in .env",
        )

    resolved = detect_mode(prompt, mode)
    run_id = _run_id()
    run_dir = workspace_path() / f"{resolved}_{run_id}"
    run_dir.mkdir(parents=True, exist_ok=True)

    tracer = RunTracer(run_dir=run_dir)
    if on_event:
        tracer.on_event(on_event)

    meta = {
        "run_id": run_id,
        "mode": resolved,
        "prompt": prompt,
        "gemini_keys": len(keys),
        "openrouter": bool(openrouter_api_key()),
        "started_at": datetime.now(timezone.utc).isoformat(),
    }
    (run_dir / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    tracer.log("start", detail=f"mode={resolved}", output=prompt)

    pool = GeminiKeyPool(keys)
    crew = _build_crew(resolved, prompt, run_dir, pool, tracer)

    try:
        result = crew.kickoff(inputs={"goal": prompt})
        result_text = str(result)
        (run_dir / "RESULT.md").write_text(result_text, encoding="utf-8")
        tracer.log("done", detail="Crew finished", output=result_text)
        meta["finished_at"] = datetime.now(timezone.utc).isoformat()
        meta["status"] = "ok"
        (run_dir / "meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return RunResult(
            ok=True,
            mode=resolved,
            run_id=run_id,
            run_dir=run_dir,
            result_text=result_text,
            timeline=[e.__dict__ for e in tracer.events],
        )
    except Exception as exc:  # noqa: BLE001
        err = str(exc)
        (run_dir / "ERROR.txt").write_text(err, encoding="utf-8")
        tracer.log("error", detail="Run failed", output=err)
        meta["finished_at"] = datetime.now(timezone.utc).isoformat()
        meta["status"] = "error"
        meta["error"] = err
        (run_dir / "meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return RunResult(
            ok=False,
            mode=resolved,
            run_id=run_id,
            run_dir=run_dir,
            result_text="",
            error=err,
            timeline=[e.__dict__ for e in tracer.events],
        )
