"""Remaining capacity / WAITING_QUOTA — only from configured limits or observed 429 thresholds."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from agent.usage_report import build_usage_table, load_attempts


def _load_budget_cfg() -> dict[str, Any]:
    try:
        from agent.settings import load_config

        cfg = load_config() or {}
        return dict(cfg.get("budget") or {})
    except Exception:
        return {}


def remaining_capacity_today(*, simulate_remaining: float | None = None) -> dict[str, Any]:
    """Per-route remaining cycles today.

    Capacity only when limit is known (config rpd or first daily-429 threshold).
    Routes with limit=UNKNOWN get remaining_cycles=None (not estimated from averages).
    """
    import os

    cfg = _load_budget_cfg()
    cycle_reqs = float(cfg.get("cycle_requests_assumption", 8))
    min_remaining = float(cfg.get("min_remaining_cycles", 1.0))
    if simulate_remaining is None:
        env_sim = os.environ.get("AGENT_BUDGET_SIMULATE_REMAINING", "").strip()
        if env_sim != "":
            simulate_remaining = float(env_sim)

    report = build_usage_table()
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    routes = []
    best: dict[str, Any] | None = None

    for r in report.get("routes") or []:
        req_today = int((r.get("requests_by_day") or {}).get(today, 0))
        ok_today = int((r.get("success_by_day") or {}).get(today, 0))
        limit_kind = r.get("limit") or "UNKNOWN"
        rpd = r.get("limit_rpd")
        entry: dict[str, Any] = {
            "route": r["route"],
            "req_today_measured": req_today,
            "ok_today_measured": ok_today,
            "limit": limit_kind,
            "limit_rpd": rpd,
            "limit_source": r.get("limit_source"),
            "remaining_cycles_estimate": None,
            "remaining_source": "limit=UNKNOWN — no capacity figure",
            "cycle_requests_assumption": cycle_reqs,
            "cooldown_seconds_sum_measured": r.get("cooldown_seconds_sum"),
            "avg_input_tokens_measured": r.get("avg_input_tokens_per_request"),
        }
        if limit_kind != "UNKNOWN" and rpd is not None and cycle_reqs:
            remaining_req = max(0.0, float(rpd) - float(req_today))
            remaining_cycles = round(remaining_req / cycle_reqs, 2)
            entry["remaining_req"] = remaining_req
            entry["remaining_cycles_estimate"] = remaining_cycles
            entry["remaining_source"] = (
                f"max(0, limit_rpd({rpd}) − req_today({req_today})) ÷ {cycle_reqs} "
                f"[{limit_kind}]"
            )
            if best is None or remaining_cycles > float(
                best.get("remaining_cycles_estimate") or -1
            ):
                best = entry
        routes.append(entry)

    if simulate_remaining is not None:
        best = {
            "route": "SIMULATED",
            "remaining_cycles_estimate": float(simulate_remaining),
            "remaining_source": "SIMULATED low capacity",
            "cycle_requests_assumption": cycle_reqs,
            "limit": "SIMULATED",
        }

    resume_at = _estimate_resume_at(report)
    return {
        "today": today,
        "min_remaining_cycles": min_remaining,
        "routes": routes,
        "chosen_route": best,
        "resume_at": resume_at,
        "labels": {
            "req": (
                "req = upstream attempts logged in proxy_attempts.jsonl "
                "(includes 429s and errors, not only successes)"
            ),
            "success": "success = status ok/200 rows only",
            "remaining_cycles": (
                "capacity only from configured limits or observed daily-429 threshold; "
                "limit=UNKNOWN → no cycles figure"
            ),
        },
    }


def _estimate_resume_at(report: dict[str, Any]) -> str:
    now = datetime.now(timezone.utc)
    midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    max_cool = 0.0
    for r in report.get("routes") or []:
        if (r.get("429_by_kind") or {}).get("daily"):
            max_cool = max(max_cool, 3600.0)
    cool_end = now + timedelta(seconds=max_cool) if max_cool else now
    resume = max(midnight, cool_end)
    return resume.replace(microsecond=0).isoformat()


def check_cycle_budget(*, simulate_remaining: float | None = None) -> dict[str, Any]:
    snap = remaining_capacity_today(simulate_remaining=simulate_remaining)
    min_rem = float(snap["min_remaining_cycles"])
    chosen = snap.get("chosen_route") or {}
    rem = chosen.get("remaining_cycles_estimate")
    if rem is None:
        return {
            "ok": True,
            "reason": (
                "no known limit on any route (all UNKNOWN or empty) — "
                "allowing cycle; set limits with: python -m agent limits set <route> --rpd N"
            ),
            "snapshot": snap,
        }
    if float(rem) < min_rem:
        return {
            "ok": False,
            "reason": (
                f"estimated remaining cycles {rem} < threshold {min_rem} "
                f"on route {chosen.get('route')}"
            ),
            "route": chosen.get("route"),
            "resume_at": snap.get("resume_at"),
            "snapshot": snap,
        }
    return {
        "ok": True,
        "reason": f"remaining_cycles_estimate={rem} >= {min_rem}",
        "route": chosen.get("route"),
        "resume_at": snap.get("resume_at"),
        "snapshot": snap,
    }
