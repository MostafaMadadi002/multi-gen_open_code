"""Small engine interface. Only OpenCode-specific code lives in this package."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Protocol


@dataclass
class SessionInfo:
    id: str
    title: str = ""
    raw: dict[str, Any] | None = None


@dataclass
class EngineEvent:
    type: str
    data: dict[str, Any]


class Engine(Protocol):
    def start_session(self, title: str = "", directory: str | None = None) -> SessionInfo: ...
    def send_prompt(self, session_id: str, prompt: str, *, model: str | None = None) -> list[EngineEvent]: ...
    def stream_events(self, session_id: str) -> Iterable[EngineEvent]: ...
    def list_sessions(self) -> list[SessionInfo]: ...
    def get_diff(self, session_id: str) -> str: ...
    def abort(self, session_id: str) -> None: ...
    def approve(self, session_id: str, request_id: str) -> None: ...


def resolve_opencode_bin() -> str:
    """Find opencode executable on Windows/Unix PATH and common npm locations."""
    found = shutil.which("opencode")
    if found:
        return found
    npm = os.environ.get("APPDATA", "")
    candidates = [
        Path(npm) / "npm" / "opencode.cmd",
        Path(npm) / "npm" / "node_modules" / "opencode-ai" / "bin" / "opencode.exe",
        Path.home() / "AppData" / "Roaming" / "npm" / "opencode.cmd",
        Path.home()
        / "AppData"
        / "Roaming"
        / "npm"
        / "node_modules"
        / "opencode-ai"
        / "bin"
        / "opencode.exe",
    ]
    for c in candidates:
        if c.exists():
            return str(c)
    return "opencode"


class OpenCodeEngine:
    """Thin CLI wrapper for M0. HTTP/SDK streaming comes in M1."""

    def __init__(self, opencode_bin: str | None = None) -> None:
        self.bin = opencode_bin or resolve_opencode_bin()

    def _run(self, args: list[str], *, cwd: str | None = None, timeout: int = 600) -> subprocess.CompletedProcess[str]:
        # shell=True needed on Windows when invoking .cmd shims from npm
        use_shell = self.bin.lower().endswith((".cmd", ".bat"))
        cmd: list[str] | str
        if use_shell:
            quoted = subprocess.list2cmdline([self.bin, *args])
            cmd = quoted
        else:
            cmd = [self.bin, *args]
        return subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
            shell=use_shell,
        )

    def version(self) -> str:
        proc = self._run(["--version"], timeout=30)
        return (proc.stdout or proc.stderr or "").strip()

    def start_session(self, title: str = "", directory: str | None = None) -> SessionInfo:
        # M0: sessions are created implicitly by `opencode run`
        return SessionInfo(id="pending", title=title)

    def send_prompt(
        self,
        session_id: str,
        prompt: str,
        *,
        model: str | None = None,
        directory: str | None = None,
        auto: bool = True,
    ) -> list[EngineEvent]:
        args = ["run", "--format", "json"]
        if auto:
            args.append("--auto")
        if model:
            args.extend(["--model", model])
        if directory:
            args.extend(["--dir", directory])
        if session_id and session_id != "pending":
            args.extend(["--session", session_id])
        args.append(prompt)
        proc = self._run(args, cwd=directory, timeout=900)
        events: list[EngineEvent] = []
        for line in (proc.stdout or "").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
                events.append(EngineEvent(type=payload.get("type", "event"), data=payload))
            except json.JSONDecodeError:
                events.append(EngineEvent(type="stdout", data={"text": line}))
        if proc.returncode != 0:
            events.append(
                EngineEvent(
                    type="error",
                    data={
                        "returncode": proc.returncode,
                        "stderr": (proc.stderr or "")[-4000:],
                    },
                )
            )
        return events

    def stream_events(self, session_id: str) -> Iterable[EngineEvent]:
        yield EngineEvent(type="info", data={"msg": "stream_events via serve/SDK lands in M1"})

    def list_sessions(self) -> list[SessionInfo]:
        proc = self._run(["session", "list", "--format", "json"], timeout=60)
        if proc.returncode != 0:
            return []
        try:
            data = json.loads(proc.stdout or "[]")
        except json.JSONDecodeError:
            return []
        if isinstance(data, list):
            return [SessionInfo(id=str(x.get("id", "")), title=str(x.get("title", "")), raw=x) for x in data]
        return []

    def get_diff(self, session_id: str) -> str:
        return ""  # filled in M1 from server API / git

    def abort(self, session_id: str) -> None:
        return None

    def approve(self, session_id: str, request_id: str) -> None:
        return None

    def run_once(
        self,
        prompt: str,
        *,
        directory: Path | str,
        model: str | None = None,
        auto: bool = True,
    ) -> tuple[int, str, str, list[EngineEvent]]:
        directory = str(directory)
        args = ["run", "--format", "json"]
        if auto:
            args.append("--auto")
        if model:
            args.extend(["--model", model])
        args.extend(["--dir", directory, prompt])
        proc = self._run(args, cwd=directory, timeout=900)
        events: list[EngineEvent] = []
        for line in (proc.stdout or "").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
                events.append(EngineEvent(type=payload.get("type", "event"), data=payload))
            except json.JSONDecodeError:
                events.append(EngineEvent(type="stdout", data={"text": line}))
        return proc.returncode, proc.stdout or "", proc.stderr or "", events
