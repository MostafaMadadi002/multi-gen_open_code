"""Readable CLI tables for board and jobs."""

from __future__ import annotations

from typing import Any


def _trunc(s: Any, n: int) -> str:
    t = "" if s is None else str(s).replace("\n", " ")
    return t if len(t) <= n else t[: n - 1] + "…"


def print_board_table(tasks: list[dict[str, Any]]) -> None:
    if not tasks:
        print("(board empty)")
        return
    print(
        f"{'id':<16} {'assignee':<10} {'status':<8} {'pri':<6} {'title':<36} acceptance"
    )
    print("-" * 120)
    for t in tasks:
        print(
            f"{_trunc(t.get('id'), 16):<16} "
            f"{_trunc(t.get('assignee'), 10):<10} "
            f"{_trunc(t.get('status'), 8):<8} "
            f"{_trunc(t.get('priority'), 6):<6} "
            f"{_trunc(t.get('title'), 36):<36} "
            f"{_trunc(t.get('acceptance'), 48)}"
        )


def print_jobs_table(jobs: list[dict[str, Any]]) -> None:
    if not jobs:
        print("(jobs empty)")
        return
    print(
        f"{'id':<16} {'status':<10} {'fit':<5} {'due':<12} {'title':<28} proposal_path"
    )
    print("-" * 120)
    for j in jobs:
        fit = j.get("fit_score")
        fit_s = "" if fit is None else str(fit)
        print(
            f"{_trunc(j.get('id'), 16):<16} "
            f"{_trunc(j.get('status'), 10):<10} "
            f"{_trunc(fit_s, 5):<5} "
            f"{_trunc(j.get('follow_up_at'), 12):<12} "
            f"{_trunc(j.get('title'), 28):<28} "
            f"{_trunc(j.get('proposal_path'), 40)}"
        )
