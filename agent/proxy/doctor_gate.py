"""Refuse routing to upstream models marked no_tool_support by doctor."""

from __future__ import annotations

from typing import Any

from agent.doctor import load_doctor_report


def blocked_upstream_models(*, require_tools: bool = True) -> set[str]:
    """Upstream model ids excluded from chains after a failing doctor probe.

    Transient 429 / cooling are NOT hard-blocked (may recover).
    Failures: no_tool_support, invalid, error, timeout, failed round-trip.
    """
    report = load_doctor_report()
    if not report:
        return set()
    blocked: set[str] = set()
    for row in report.get("rows") or []:
        status = str(row.get("status") or row.get("tools") or "").lower()
        upstream = row.get("upstream_model") or row.get("model")
        if not upstream:
            continue
        err = str(row.get("last_error") or row.get("error") or "")
        # Transient rate limits / cooling — keep eligible.
        if status in ("rate-limited", "cooling") or "429" in err or "cooling" in err.lower():
            continue
        if status == "invalid":
            blocked.add(str(upstream))
            continue
        if not require_tools and status in ("ok", "pass", "passed", "healthy"):
            continue
        # Hard-block tool incapability and other hard failures.
        if status in {
            "no_tool_support",
            "fail",
            "failed",
            "error",
            "timeout",
            "broken",
        } or row.get("tools") == "no_tool_support":
            blocked.add(str(upstream))
            continue
        # OpenRouter probe rows: require explicit pass/ok when tools required
        if require_tools and str(row.get("kind") or "") == "openrouter_probe":
            if status not in ("ok", "pass", "passed", "healthy", "tools_ok"):
                if "429" not in err and "cooling" not in err.lower():
                    blocked.add(str(upstream))
    return blocked


def filter_chain_for_tools(
    chain: list[dict[str, Any]], *, requires_tools: bool
) -> tuple[list[dict[str, Any]], list[str]]:
    if not requires_tools:
        return chain, []
    blocked = blocked_upstream_models(require_tools=True)
    kept: list[dict[str, Any]] = []
    skipped: list[str] = []
    for attempt in chain:
        up_model = str(attempt.get("upstream_model") or "")
        if up_model in blocked:
            skipped.append(f"doctor_blocked:{up_model}")
            continue
        kept.append(attempt)
    return kept, skipped
