"""Start OpenCode runs and persist every JSON event."""

from __future__ import annotations

import json
import subprocess
import threading
from pathlib import Path
from typing import Any, Callable

from agent.adapters.opencode.engine import resolve_opencode_bin
from agent.console.store import append_event, read_meta, write_meta
from agent.settings import load_config

Listener = Callable[[dict[str, Any]], None]

_active: dict[str, subprocess.Popen[str]] = {}
_lock = threading.Lock()


def _notify(listeners: list[Listener], event: dict[str, Any]) -> None:
    for fn in listeners:
        try:
            fn(event)
        except Exception:  # noqa: BLE001
            pass


def create_pending_run(
    *,
    prompt: str,
    project_dir: str,
    model: str | None = None,
    mode: str = "coding",
) -> dict[str, Any]:
    from agent.console.store import new_run_id

    cfg = load_config()
    model = model or cfg.get("default_model") or "free-proxy/coding"
    run_id = new_run_id()
    meta = {
        "id": run_id,
        "status": "awaiting_approval",
        "prompt": prompt,
        "project_dir": str(Path(project_dir).resolve()),
        "model": model,
        "mode": mode,
        "opencode": (cfg.get("opencode") or {}).get("version_pin"),
    }
    write_meta(run_id, meta)
    append_event(
        run_id,
        {
            "kind": "approval_needed",
            "status": "waiting",
            "agent": "console",
            "model": model,
            "detail": "Allow OpenCode to write files and run commands in this project folder?",
            "command": f"opencode run --format json --dir {meta['project_dir']} --model {model}",
            "project_dir": meta["project_dir"],
            "prompt": prompt,
        },
    )
    return meta


def approve_and_start(run_id: str, listeners: list[Listener] | None = None) -> dict[str, Any]:
    meta = read_meta(run_id)
    if not meta:
        raise ValueError("unknown run")
    append_event(
        run_id,
        {
            "kind": "approval",
            "status": "ok",
            "agent": "user",
            "detail": "Approved — starting OpenCode",
            "command": meta.get("prompt", "")[:200],
        },
    )
    meta["status"] = "running"
    write_meta(run_id, meta)
    thread = threading.Thread(
        target=_run_opencode,
        args=(run_id, listeners or []),
        daemon=True,
    )
    thread.start()
    return meta


def deny_run(run_id: str) -> dict[str, Any]:
    meta = read_meta(run_id)
    append_event(
        run_id,
        {
            "kind": "approval",
            "status": "error",
            "agent": "user",
            "detail": "Denied by user",
        },
    )
    meta["status"] = "denied"
    write_meta(run_id, meta)
    return meta


def _run_opencode(run_id: str, listeners: list[Listener]) -> None:
    meta = read_meta(run_id)
    prompt = meta["prompt"]
    directory = meta["project_dir"]
    model = meta.get("model") or "free-proxy/coding"
    bin_path = resolve_opencode_bin()

    append_event(
        run_id,
        {
            "kind": "start",
            "status": "ok",
            "agent": "opencode",
            "model": model,
            "detail": f"Starting OpenCode {meta.get('opencode')}",
            "output": prompt,
        },
    )
    _notify(listeners, {"run_id": run_id, "kind": "start"})

    args = [
        bin_path,
        "run",
        "--format",
        "json",
        "--auto",
        "--model",
        model,
        "--dir",
        directory,
        prompt,
    ]
    use_shell = str(bin_path).lower().endswith((".cmd", ".bat"))
    try:
        proc = subprocess.Popen(
            subprocess.list2cmdline(args) if use_shell else args,
            cwd=directory,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            shell=use_shell,
        )
    except Exception as exc:  # noqa: BLE001
        ev = append_event(
            run_id,
            {
                "kind": "error",
                "status": "error",
                "detail": f"failed to spawn opencode: {exc}",
            },
        )
        meta["status"] = "error"
        write_meta(run_id, meta)
        _notify(listeners, ev)
        return

    with _lock:
        _active[run_id] = proc

    assert proc.stdout is not None
    for line in proc.stdout:
        line = line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            ev = append_event(
                run_id,
                {"kind": "stdout", "status": "ok", "output": line[:2000]},
            )
            _notify(listeners, ev)
            continue

        ev_type = payload.get("type") or "event"
        part = payload.get("part") or {}
        tool = part.get("tool") or (part.get("state") or {}).get("input", {})
        status = "ok"
        detail = ""
        output = ""
        agent = "opencode"
        if ev_type == "tool_use":
            state = part.get("state") or {}
            detail = f"tool:{part.get('tool')}"
            output = str(state.get("output") or "")[:3000]
            if state.get("status") == "error":
                status = "error"
        elif ev_type == "text":
            output = str(part.get("text") or "")[:3000]
            detail = "model text"
        elif ev_type == "error":
            status = "error"
            output = json.dumps(payload.get("error") or payload)[:3000]
            detail = "OpenCode error"
        elif ev_type in ("step_start", "step_finish"):
            detail = ev_type
        else:
            detail = ev_type
            output = json.dumps(payload)[:1500]

        ev = append_event(
            run_id,
            {
                "kind": ev_type,
                "status": status,
                "agent": agent,
                "model": model,
                "tool": part.get("tool"),
                "detail": detail,
                "output": output,
                "raw_type": ev_type,
            },
        )
        _notify(listeners, ev)

    code = proc.wait(timeout=30)
    stderr = ""
    if proc.stderr:
        stderr = proc.stderr.read()[-2000:]
    if code != 0:
        ev = append_event(
            run_id,
            {
                "kind": "error",
                "status": "error",
                "detail": f"opencode exit {code}",
                "output": stderr,
            },
        )
        meta["status"] = "error"
        _notify(listeners, ev)
    else:
        ev = append_event(
            run_id,
            {
                "kind": "done",
                "status": "ok",
                "detail": "OpenCode finished",
                "model": model,
            },
        )
        meta["status"] = "finished"
        _notify(listeners, ev)
    write_meta(run_id, meta)
    with _lock:
        _active.pop(run_id, None)


def abort_run(run_id: str) -> None:
    with _lock:
        proc = _active.get(run_id)
    if proc and proc.poll() is None:
        proc.terminate()
        append_event(run_id, {"kind": "abort", "status": "error", "detail": "aborted by user"})
        meta = read_meta(run_id)
        meta["status"] = "aborted"
        write_meta(run_id, meta)
