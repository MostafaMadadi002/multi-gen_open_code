"""Read/write tools scoped to a run workspace directory."""

from __future__ import annotations

from pathlib import Path

from crewai.tools import tool


def make_file_tools(run_dir: Path):
    """Return CrewAI tools that can only touch files under run_dir."""
    run_dir = run_dir.resolve()
    run_dir.mkdir(parents=True, exist_ok=True)

    def _safe_path(relative: str) -> Path:
        candidate = (run_dir / relative).resolve()
        if not str(candidate).startswith(str(run_dir)):
            raise ValueError(f"Path escapes workspace: {relative}")
        return candidate

    @tool("list_workspace_files")
    def list_workspace_files() -> str:
        """List all files currently in this run's workspace directory."""
        files = sorted(
            p.relative_to(run_dir).as_posix()
            for p in run_dir.rglob("*")
            if p.is_file()
        )
        return "\n".join(files) if files else "(empty workspace)"

    @tool("read_workspace_file")
    def read_workspace_file(relative_path: str) -> str:
        """Read a text file from the run workspace. Pass a relative path."""
        path = _safe_path(relative_path)
        if not path.exists():
            return f"ERROR: file not found: {relative_path}"
        return path.read_text(encoding="utf-8")

    @tool("write_workspace_file")
    def write_workspace_file(relative_path: str, content: str) -> str:
        """Write text content to a relative path inside the run workspace."""
        path = _safe_path(relative_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return f"Wrote {len(content)} chars to {relative_path}"

    return [list_workspace_files, read_workspace_file, write_workspace_file]
