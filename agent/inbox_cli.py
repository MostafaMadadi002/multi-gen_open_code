"""Inbox helpers: paste/clipboard → agent-data/inbox/jobs/<timestamp>.txt."""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

from agent.job_lint import inbox_jobs_dir


def _read_clipboard() -> str:
    try:
        import ctypes

        CF_UNICODETEXT = 13
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        user32.OpenClipboard(0)
        try:
            handle = user32.GetClipboardData(CF_UNICODETEXT)
            if not handle:
                return ""
            ptr = kernel32.GlobalLock(handle)
            try:
                return ctypes.wstring_at(ptr)
            finally:
                kernel32.GlobalUnlock(handle)
        finally:
            user32.CloseClipboard()
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"clipboard read failed: {exc}") from exc


def inbox_add(*, from_clipboard: bool = False, text: str | None = None) -> Path:
    if text is None:
        if from_clipboard:
            text = _read_clipboard()
        elif not sys.stdin.isatty():
            text = sys.stdin.read()
        else:
            text = _read_clipboard()
    body = (text or "").strip()
    if not body:
        raise ValueError("empty input — pipe text, or copy to clipboard then: agent inbox add")
    dest_dir = inbox_jobs_dir()
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = dest_dir / f"{ts}.txt"
    path.write_text(body + "\n", encoding="utf-8")
    return path


def inbox_list() -> list[Path]:
    d = inbox_jobs_dir()
    return sorted(d.glob("*.txt"), key=lambda p: p.stat().st_mtime, reverse=True)
