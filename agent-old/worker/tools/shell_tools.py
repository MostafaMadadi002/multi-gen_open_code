"""Optional constrained shell tool for phase-1 smoke checks."""

from __future__ import annotations

import subprocess
from pathlib import Path

from crewai.tools import tool

# Keep phase-1 shell usage narrow and local.
_ALLOWED_PREFIXES = (
    "python ",
    "python.exe ",
    "py ",
    "pip ",
    "dir",
    "ls",
    "type ",
    "Get-ChildItem",
)


def make_shell_tools(run_dir: Path):
    run_dir = run_dir.resolve()
    run_dir.mkdir(parents=True, exist_ok=True)

    @tool("run_safe_command")
    def run_safe_command(command: str) -> str:
        """Run a short allow-listed local command inside the run workspace.

        Allowed prefixes: python, pip, dir/ls, type, Get-ChildItem.
        """
        stripped = command.strip()
        if not any(stripped.startswith(prefix) for prefix in _ALLOWED_PREFIXES):
            return (
                "ERROR: command not allow-listed. "
                f"Allowed prefixes: {_ALLOWED_PREFIXES}"
            )
        try:
            completed = subprocess.run(
                stripped,
                shell=True,
                cwd=str(run_dir),
                capture_output=True,
                text=True,
                timeout=60,
            )
        except subprocess.TimeoutExpired:
            return "ERROR: command timed out after 60s"
        out = (completed.stdout or "") + (completed.stderr or "")
        return f"exit={completed.returncode}\n{out}".strip()

    return [run_safe_command]
