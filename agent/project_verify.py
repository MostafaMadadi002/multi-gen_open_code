"""Verify project launch docs (README) match real files and commands."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

_UVICORN_MOD = re.compile(
    r"uvicorn\s+([A-Za-z0-9_.]+):([A-Za-z_][A-Za-z0-9_]*)",
    re.I,
)
_CD_LINE = re.compile(
    r"(?:^|\n)\s*(?:cd|Set-Location)\s+([^\n\r]+)",
    re.I,
)
_PATH_HINT = re.compile(
    r"(?:[A-Za-z]:\\[^\s`\"'<>|]+|/Users/[^\s`\"'<>|]+|~/[^\s`\"'<>|]+)",
)


def _norm(p: str) -> str:
    return str(Path(p).expanduser())


def verify_launch_docs(project_dir: str, *, readme_name: str = "README.md") -> dict[str, Any]:
    """Check README exists under project_dir and launch commands point at real modules/files."""
    root = Path(_norm(project_dir)).resolve()
    issues: list[str] = []
    notes: list[str] = []
    checked: dict[str, Any] = {
        "project_dir": str(root),
        "readme": None,
        "uvicorn": [],
        "paths_mentioned": [],
    }

    if not root.is_dir():
        return {
            "ok": False,
            "passed": False,
            "issues": [f"project_dir missing: {root}"],
            "notes": notes,
            "checked": checked,
        }

    # Refuse agent-data datastore as an app project root
    if root.name.lower() == "agent-data" and (root / "goals").is_dir():
        issues.append(
            "project_dir is agent-data (agent store), not the app. "
            "Use C:\\Users\\Mostafa_Madadi\\agent-projects\\<slug>."
        )

    readme = root / readme_name
    checked["readme"] = str(readme)
    if not readme.is_file():
        issues.append(f"README missing: {readme}")
        return {
            "ok": False,
            "passed": False,
            "issues": issues,
            "notes": notes,
            "checked": checked,
        }

    text = readme.read_text(encoding="utf-8", errors="replace")
    if len(text.strip()) < 80:
        issues.append("README too short to be a launch guide")

    has_fa = bool(re.search(r"[\u0600-\u06FF]", text))
    has_en = bool(re.search(r"\b(English|Introduction|Quick Start|Launch|Run)\b", text, re.I)) or (
        "English" in text or "## EN" in text or "🇬🇧" in text
    )
    if not has_fa:
        issues.append("README missing Persian section")
    if not has_en:
        issues.append("README missing English section")

    for m in _UVICORN_MOD.finditer(text):
        mod, app = m.group(1), m.group(2)
        checked["uvicorn"].append(f"{mod}:{app}")
        # module path: a.b.c -> a/b/c.py or a/b/c/__init__.py
        parts = mod.split(".")
        py = root.joinpath(*parts[:-1], f"{parts[-1]}.py") if len(parts) >= 1 else None
        pkg = root.joinpath(*parts)
        ok_mod = False
        if py and py.is_file():
            ok_mod = True
        elif (pkg / "__init__.py").is_file():
            ok_mod = True
        elif len(parts) == 1 and (root / f"{parts[0]}.py").is_file():
            ok_mod = True
        if not ok_mod:
            issues.append(
                f"uvicorn module not found under project: {mod}:{app} "
                f"(expected {parts[-1]}.py in {root})"
            )

    # Absolute paths mentioned should exist if they look like folders/files we control
    for m in _PATH_HINT.finditer(text):
        raw = m.group(0).rstrip(").,;`\"'")
        checked["paths_mentioned"].append(raw)
        try:
            p = Path(_norm(raw))
        except Exception:
            continue
        # Only enforce paths under agent-projects / this project
        low = str(p).lower()
        if "agent-projects" in low or str(root).lower() in low:
            if not p.exists():
                issues.append(f"README path does not exist: {raw}")

    # Common wrong pattern from previous failure
    if "src.web.app" in text and not (root / "src" / "web" / "app.py").is_file():
        issues.append("README references src.web.app but src/web/app.py does not exist")

    if "requirements.txt" in text and not (root / "requirements.txt").is_file():
        issues.append("README references requirements.txt but file is missing")

    # Prefer real entrypoints noted
    if (root / "web_app.py").is_file() and "web_app:app" not in text and not checked["uvicorn"]:
        notes.append("web_app.py exists; README should document: uvicorn web_app:app --reload")

    passed = len(issues) == 0
    return {
        "ok": passed,
        "passed": passed,
        "issues": issues,
        "notes": notes,
        "checked": checked,
        "instruction": (
            "If passed=false, fix README under project_dir (not agent-data), "
            "then re-run verify_launch_docs. Do not claim Done and verified."
        ),
    }
