"""Usage reality table from proxy_attempts.jsonl (observed usage vs configured/429 limits)."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from agent.proxy.attempt_log import ATTEMPTS_PATH

REQ_DEFINITION = (
    "req = every upstream attempt row in proxy_attempts.jsonl "
    "(includes 429s, transport errors, and successes — NOT only successful responses)"
)
SUCCESS_DEFINITION = "success = rows whose status is ok or HTTP 200"


def _day(ts: str) -> str:
    try:
        t = ts[:-1] + "+00:00" if ts.endswith("Z") else ts
        dt = datetime.fromisoformat(t)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%d")
    except ValueError:
        return ts[:10] if ts else "unknown"


def _route(row: dict[str, Any]) -> str:
    up = str(row.get("upstream") or "unknown")
    model = str(row.get("upstream_model") or "")
    key = str(row.get("key_label") or row.get("key") or "")
    if up == "gemini":
        return f"gemini/{model}|{key}"
    if up in ("openrouter", "or"):
        return f"openrouter/{model}|{key}"
    return f"{up}/{model}|{key}"


def _is_success(row: dict[str, Any]) -> bool:
    status = row.get("status")
    if status is None:
        status = row.get("result")
    s = str(status)
    return s in ("ok", "200") or status == 200


def _is_429(row: dict[str, Any]) -> bool:
    status = row.get("status")
    if status is None:
        status = row.get("result")
    return str(status) == "429" or status == 429


def _is_daily_429(row: dict[str, Any]) -> bool:
    if not _is_429(row):
        return False
    kind = str(row.get("limit_kind") or "").lower()
    return kind == "daily" or "daily" in kind


def load_attempts() -> list[dict[str, Any]]:
    if not ATTEMPTS_PATH.is_file():
        return []
    out = []
    for line in ATTEMPTS_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def _first_daily_429_threshold(rows: list[dict[str, Any]], route: str) -> dict[str, Any] | None:
    """Request count on that UTC day when the first daily 429 for this route occurred."""
    by_day: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        if _route(r) != route:
            continue
        by_day[_day(str(r.get("time") or ""))].append(r)
    best = None
    for day, day_rows in sorted(by_day.items()):
        # preserve file order within day
        count = 0
        for r in day_rows:
            count += 1
            if _is_daily_429(r):
                cand = {
                    "day": day,
                    "req_count_at_first_daily_429": count,
                    "source": "observed_429_threshold",
                }
                if best is None:
                    best = cand
                break
    return best


def build_usage_table(rows: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    from agent.limits_cli import get_limits, match_limit

    rows = rows if rows is not None else load_attempts()
    limits_cfg = get_limits()
    per: dict[str, dict[str, Any]] = {}
    token_rows = 0
    for r in rows:
        route = _route(r)
        day = _day(str(r.get("time") or ""))
        bucket = per.setdefault(
            route,
            {
                "requests_by_day": defaultdict(int),
                "success_by_day": defaultdict(int),
                "ok": 0,
                "429_by_kind": defaultdict(int),
                "other_errors": 0,
                "cooldown_s_sum": 0.0,
                "cooldown_events": 0,
                "input_tokens_sum": 0,
                "input_tokens_n": 0,
                "output_tokens_sum": 0,
                "output_tokens_n": 0,
                "ms_sum": 0.0,
                "ms_n": 0,
                "daily_429_count": 0,
            },
        )
        bucket["requests_by_day"][day] += 1
        if _is_success(r):
            bucket["ok"] += 1
            bucket["success_by_day"][day] += 1
        elif _is_429(r):
            kind = str(r.get("limit_kind") or "unknown")
            bucket["429_by_kind"][kind] += 1
            if kind == "daily" or "daily" in kind.lower():
                bucket["daily_429_count"] += 1
            cd = float(r.get("cooldown_s") or 0)
            if cd > 0:
                bucket["cooldown_s_sum"] += cd
                bucket["cooldown_events"] += 1
        else:
            status = str(r.get("status") or r.get("result") or "")
            if status not in ("", "None"):
                bucket["other_errors"] += 1

        it = r.get("input_tokens")
        if it is None and isinstance(r.get("usage"), dict):
            it = r["usage"].get("prompt_tokens")
        if it is not None:
            try:
                bucket["input_tokens_sum"] += int(it)
                bucket["input_tokens_n"] += 1
                token_rows += 1
            except (TypeError, ValueError):
                pass
        ot = r.get("output_tokens")
        if ot is None and isinstance(r.get("usage"), dict):
            ot = r["usage"].get("completion_tokens")
        if ot is not None:
            try:
                bucket["output_tokens_sum"] += int(ot)
                bucket["output_tokens_n"] += 1
            except (TypeError, ValueError):
                pass
        if r.get("ms") is not None:
            bucket["ms_sum"] += float(r["ms"])
            bucket["ms_n"] += 1

    cycle_reqs = 8
    try:
        from agent.settings import load_config

        cycle_reqs = int((load_config().get("budget") or {}).get("cycle_requests_assumption", 8))
    except Exception:
        pass

    routes_out = []
    capacity = []
    for route, b in sorted(per.items()):
        days = dict(b["requests_by_day"])
        succ_days = dict(b["success_by_day"])
        avg_day = sum(days.values()) / max(len(days), 1)
        avg_succ = sum(succ_days.values()) / max(len(succ_days) or len(days), 1)
        avg_in = (
            b["input_tokens_sum"] / b["input_tokens_n"] if b["input_tokens_n"] else None
        )
        avg_out = (
            b["output_tokens_sum"] / b["output_tokens_n"] if b["output_tokens_n"] else None
        )
        n429 = sum(b["429_by_kind"].values())
        daily_429 = int(b["daily_429_count"] or b["429_by_kind"].get("daily", 0))
        matched_key, lim = match_limit(route, limits_cfg)
        thresh = _first_daily_429_threshold(rows, route)

        if lim and lim.get("rpd") is not None:
            limit_kind = "configured"
            rpd = int(lim["rpd"])
            rpm = lim.get("rpm")
            limit_source = f"config limits[{matched_key!r}]"
        elif thresh:
            limit_kind = "observed_429"
            rpd = int(thresh["req_count_at_first_daily_429"])
            rpm = None
            limit_source = (
                f"first daily 429 on {thresh['day']} at req#{rpd}"
            )
        else:
            limit_kind = "UNKNOWN"
            rpd = None
            rpm = lim.get("rpm") if lim else None
            limit_source = "no configured rpd and no daily 429 observed"

        route_row = {
            "route": route,
            "requests_by_day": days,
            "success_by_day": succ_days,
            "days_observed": len(days),
            "avg_requests_per_day_observed": round(avg_day, 1),
            "avg_successes_per_day_observed": round(avg_succ, 1),
            "ok": b["ok"],
            "successes": b["ok"],
            "429_by_kind": dict(b["429_by_kind"]),
            "other_errors": b["other_errors"],
            "cooldown_seconds_sum": round(b["cooldown_s_sum"], 1),
            "cooldown_events": b["cooldown_events"],
            "avg_input_tokens_per_request": (
                round(avg_in, 1) if avg_in is not None else None
            ),
            "avg_output_tokens_per_request": (
                round(avg_out, 1) if avg_out is not None else None
            ),
            "input_token_samples": b["input_tokens_n"],
            "output_token_samples": b["output_tokens_n"],
            "avg_latency_ms": (
                round(b["ms_sum"] / b["ms_n"], 1) if b["ms_n"] else None
            ),
            "limit": limit_kind,
            "limit_rpd": rpd,
            "limit_rpm": rpm,
            "limit_source": limit_source,
        }
        routes_out.append(route_row)

        cap: dict[str, Any] = {
            "route": route,
            "observed": {
                "avg_req_per_day": round(avg_day, 1),
                "avg_success_per_day": round(avg_succ, 1),
                "success_total": b["ok"],
                "429_total": n429,
                "daily_429_total": daily_429,
                "avg_input_tokens": (
                    round(avg_in, 1) if avg_in is not None else None
                ),
                "avg_output_tokens": (
                    round(avg_out, 1) if avg_out is not None else None
                ),
            },
            "limit": limit_kind,
            "limit_rpd": rpd,
            "limit_rpm": rpm,
            "limit_source": limit_source,
            "cycles_per_day": None,
            "cycles_note": None,
        }
        if limit_kind == "UNKNOWN":
            cap["cycles_note"] = (
                "limit=UNKNOWN — no cycles/day figure; showing observed usage only"
            )
        else:
            assert rpd is not None
            cycles = round(float(rpd) / float(cycle_reqs), 1) if cycle_reqs else None
            cap["cycles_per_day"] = cycles
            cap["cycles_note"] = (
                f"cycles/day ≈ limit_rpd({rpd}) ÷ cycle_requests_assumption({cycle_reqs}) "
                f"[from {limit_kind}]"
            )
        capacity.append(cap)

    return {
        "source": str(ATTEMPTS_PATH),
        "rows": len(rows),
        "token_rows_with_usage": token_rows,
        "definitions": {"req": REQ_DEFINITION, "success": SUCCESS_DEFINITION},
        "token_note": (
            "MEASURED only when proxy logged input_tokens/output_tokens/usage. "
            "Historical rows before token logging have null averages."
        ),
        "routes": routes_out,
        "capacity": capacity,
        "capacity_estimate": capacity,  # back-compat alias
        "assumptions": {
            "manager_plus_coder_cycle_requests": cycle_reqs,
            "note": (
                "cycles/day only when limit is configured (--rpd) or inferred "
                "from first daily 429 request count; otherwise limit=UNKNOWN"
            ),
        },
    }


def print_usage_table(report: dict[str, Any] | None = None) -> None:
    from agent.status import proxy_is_up

    report = report or build_usage_table()
    live = proxy_is_up()
    print(f"source: {report['source']}")
    if live:
        print("proxy: UP (live)")
    else:
        print(
            "proxy: DOWN — figures below are from historical proxy_attempts.jsonl only; "
            "NOT live quota"
        )
    print(f"rows: {report['rows']}  token_samples: {report['token_rows_with_usage']}")
    print("DEFINITIONS:")
    print(" ", report["definitions"]["req"])
    print(" ", report["definitions"]["success"])
    print(report["token_note"])
    print()
    print("=== OBSERVED USAGE ===")
    print(
        f"{'route':<44} {'avg_req/d':>9} {'success':>8} {'429s':>6} "
        f"{'cool_s':>9} {'in_tok':>8} {'out_tok':>8}"
    )
    for r in report["routes"]:
        n429 = sum(r["429_by_kind"].values())
        tok = r["avg_input_tokens_per_request"]
        otok = r["avg_output_tokens_per_request"]
        tok_s = f"{tok}" if tok is not None else "n/a"
        otok_s = f"{otok}" if otok is not None else "n/a"
        print(
            f"{r['route'][:44]:<44} {r['avg_requests_per_day_observed']:>9} "
            f"{r['successes']:>8} {n429:>6} {r['cooldown_seconds_sum']:>9} "
            f"{tok_s:>8} {otok_s:>8}"
        )
        if r["429_by_kind"]:
            print(f"  429_by_kind={r['429_by_kind']}")
        print(f"  req_by_day={r['requests_by_day']}  success_by_day={r['success_by_day']}")
    print()
    print("=== LIMIT / CAPACITY ===")
    for c in report["capacity"]:
        lim = c["limit"]
        print(f"  {c['route'][:44]}")
        print(
            f"    observed: avg_req/d={c['observed']['avg_req_per_day']} "
            f"avg_ok/d={c['observed']['avg_success_per_day']} "
            f"429s={c['observed']['429_total']} "
            f"in_tok={c['observed']['avg_input_tokens']}"
        )
        if lim == "UNKNOWN":
            print(f"    limit: UNKNOWN  ({c['limit_source']})")
            print(f"    capacity: (none — {c['cycles_note']})")
        else:
            print(
                f"    limit: {lim} rpd={c['limit_rpd']} rpm={c.get('limit_rpm')} "
                f"({c['limit_source']})"
            )
            print(f"    capacity: ~{c['cycles_per_day']} cycles/day — {c['cycles_note']}")
    print()
    print("ASSUMPTIONS:", json.dumps(report["assumptions"], ensure_ascii=False))
