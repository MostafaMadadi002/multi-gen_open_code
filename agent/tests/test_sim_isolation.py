"""Fail if approve/budget simulations mutate a real goal's state or approvals."""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
REAL_GID = "20261118-browser-snake-game-demo-58185d"
REAL_DIR = Path.home() / "agent-data" / "goals" / REAL_GID
PROVE = REPO / "agent" / ".agent" / "_prove_approve_budget.py"
PROTECTED = ("state.json", "approvals.jsonl")


def _fp() -> dict[str, str]:
    out: dict[str, str] = {}
    for name in PROTECTED:
        path = REAL_DIR / name
        out[name] = (
            hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""
        )
    return out


@pytest.mark.skipif(not REAL_DIR.is_dir(), reason="real snake goal not present")
@pytest.mark.skipif(not PROVE.is_file(), reason="prove script missing")
def test_prove_approve_budget_does_not_touch_real_goal() -> None:
    before = _fp()
    assert before.get("state.json"), "real state.json missing"
    proc = subprocess.run(
        [sys.executable, str(PROVE)],
        cwd=str(REPO),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env={**os.environ, "PYTHONPATH": str(REPO)},
        timeout=180,
    )
    after = _fp()
    assert before == after, (
        f"simulation mutated real goal files\nbefore={before}\nafter={after}\n"
        f"stdout:\n{proc.stdout[-2000:]}\nstderr:\n{proc.stderr[-2000:]}"
    )
    assert proc.returncode == 0, (
        f"prove script failed rc={proc.returncode}\n"
        f"stdout:\n{proc.stdout[-2000:]}\nstderr:\n{proc.stderr[-2000:]}"
    )
    assert "REAL goal untouched OK" in proc.stdout
    assert "BUDGET REFUSAL" in proc.stdout or "WAITING_QUOTA" in proc.stdout
