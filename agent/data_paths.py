"""Shared paths under %USERPROFILE%\\agent-data (override: AGENT_DATA_DIR)."""

from __future__ import annotations

import os
from pathlib import Path


def agent_data_dir() -> Path:
    override = os.environ.get("AGENT_DATA_DIR", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    return (Path.home() / "agent-data").resolve()


def ensure_data_layout() -> Path:
    root = agent_data_dir()
    (root / "outputs" / "proposals").mkdir(parents=True, exist_ok=True)
    (root / "outputs" / "marketing").mkdir(parents=True, exist_ok=True)
    (root / "outputs" / "digest").mkdir(parents=True, exist_ok=True)
    (root / "outputs" / "portfolio").mkdir(parents=True, exist_ok=True)
    (root / "outputs" / "sources").mkdir(parents=True, exist_ok=True)
    (root / "inbox" / "jobs").mkdir(parents=True, exist_ok=True)
    (root / "goals" / "briefs").mkdir(parents=True, exist_ok=True)
    for name, default in (
        ("profile.md", "# Profile\n\n## CONFIRMED\n\n## NEEDS CONFIRMATION\n"),
        ("profile.pending.md", "# Pending profile updates\n\n(Empty.)\n"),
        ("board.json", '{"version": 1, "tasks": []}\n'),
        ("jobs.json", '{"version": 1, "jobs": []}\n'),
        (
            "job_filters.json",
            (
                '{\n  "include": ["python", "django", "react", "telegram bot", '
                '"web scraping", "automation", "dashboard", "REST API"],\n'
                '  "exclude": ["on-site", "onsite", "senior", "5+ years", "5 years", '
                '"iOS", "Swift", "WordPress", "crypto trading", "signals", '
                '"gambling", "adult"]\n}\n'
            ),
        ),
    ):
        path = root / name
        if not path.exists():
            path.write_text(default, encoding="utf-8")
    return root


def profile_path() -> Path:
    return ensure_data_layout() / "profile.md"


def profile_pending_path() -> Path:
    return ensure_data_layout() / "profile.pending.md"


def board_path() -> Path:
    return ensure_data_layout() / "board.json"


def jobs_path() -> Path:
    return ensure_data_layout() / "jobs.json"


def proposals_dir() -> Path:
    p = ensure_data_layout() / "outputs" / "proposals"
    p.mkdir(parents=True, exist_ok=True)
    return p


def marketing_dir() -> Path:
    p = ensure_data_layout() / "outputs" / "marketing"
    p.mkdir(parents=True, exist_ok=True)
    return p


def digest_dir() -> Path:
    p = ensure_data_layout() / "outputs" / "digest"
    p.mkdir(parents=True, exist_ok=True)
    return p


def portfolio_dir() -> Path:
    p = ensure_data_layout() / "outputs" / "portfolio"
    p.mkdir(parents=True, exist_ok=True)
    return p


def job_filters_path() -> Path:
    return ensure_data_layout() / "job_filters.json"


def decisions_path() -> Path:
    return ensure_data_layout() / "DECISIONS.md"
