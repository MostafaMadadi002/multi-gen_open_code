"""CLI status table derived from recent real proxy calls (no UI)."""

from __future__ import annotations

import time
from typing import Any

import httpx

from agent.settings import gemini_keys, load_config, mask_key


def _proxy_base() -> str:
    cfg = load_config().get("proxy") or {}
    host = cfg.get("host", "127.0.0.1")
    port = int(cfg.get("port", 8787))
    return f"http://{host}:{port}"


def proxy_is_up() -> bool:
    try:
        with httpx.Client(timeout=2.0) as client:
            r = client.get(f"{_proxy_base()}/health")
            return r.status_code < 500
    except Exception:
        return False


def _fetch_proxy_status(last_n: int) -> dict[str, Any]:
    url = f"{_proxy_base()}/v1/status?last_n={last_n}"
    with httpx.Client(timeout=10.0) as client:
        r = client.get(url)
        r.raise_for_status()
        return r.json()


def _cooldown_left(cooldowns: dict[str, float], key_id: str) -> float:
    until = float(cooldowns.get(key_id, 0.0) or 0.0)
    return max(0.0, until - time.time())


def _derive_state(
    key_id: str,
    window: list[dict[str, Any]],
    cooldowns: dict[str, float],
    key_meta: dict[str, Any] | None = None,
) -> str:
    left = _cooldown_left(cooldowns, key_id)
    meta = key_meta or {}
    kind = str(meta.get("limit_kind") or "")
    if left > 0:
        if kind == "daily":
            return f"Daily quota cool ({int(left)}s)"
        if kind == "per_minute":
            return f"Per-minute cool ({int(left)}s)"
        return f"Cooling down ({int(left)}s)"

    key_calls = [c for c in window if c.get("key") == key_id]
    if not key_calls:
        return "Healthy"

    last = key_calls[-1]
    status = int(last.get("status") or 0)
    err = str(last.get("error") or "")
    if status in (401, 403) or "invalid" in err.lower():
        return "Invalid key"
    if "thought_signature" in err or "tool-call errors" in err.lower():
        return "Tool-call errors"
    if status >= 400:
        return "Degraded"
    if any("thought_signature" in str(c.get("error") or "") for c in key_calls):
        return "Tool-call errors"
    fails = sum(1 for c in key_calls if int(c.get("status") or 0) >= 400)
    if fails:
        return "Degraded"
    return "Healthy"


def build_status(*, last_n: int | None = None) -> dict[str, Any]:
    cfg = load_config()
    n = last_n or int((cfg.get("status") or {}).get("last_n", 20))
    raw = _fetch_proxy_status(n)
    window = list(raw.get("recent") or [])
    cooldowns = dict(raw.get("cooldowns") or {})
    keys = gemini_keys()
    key_meta_by_label = {
        str(k.get("label")): k for k in (raw.get("keys") or []) if isinstance(k, dict)
    }
    rows = []
    for i, _k in enumerate(keys, 1):
        kid = f"gemini#{i}"
        meta = key_meta_by_label.get(kid) or {}
        state = _derive_state(kid, window, cooldowns, meta)
        key_calls = [c for c in window if c.get("key") == kid]
        ok = sum(1 for c in key_calls if 200 <= int(c.get("status") or 0) < 400)
        fail = sum(1 for c in key_calls if int(c.get("status") or 0) >= 400)
        last_err = ""
        for c in reversed(key_calls):
            if c.get("error"):
                last_err = str(c["error"])[:80]
                break
        if meta.get("limit_detail") and (
            int(_cooldown_left(cooldowns, kid)) > 0 or meta.get("model_cooldowns_s")
        ):
            last_err = str(meta.get("limit_detail"))[:80] or last_err
        model_cd = meta.get("model_cooldowns_s") or {}
        if model_cd and int(_cooldown_left(cooldowns, kid)) <= 0:
            # Key itself free, but some models daily-cooled
            parts = [f"{m}:{int(s)}s" for m, s in model_cd.items()]
            prefix = "Daily model cool" if str(meta.get("limit_kind") or "") == "daily" else "Model cool"
            state = f"{prefix} ({', '.join(parts)})"
        rows.append(
            {
                "key": kid,
                "masked": mask_key(_k),
                "state": state,
                "ok": ok,
                "fail": fail,
                "cooldown_s": int(_cooldown_left(cooldowns, kid)),
                "last_error": last_err,
                "limit_kind": str(meta.get("limit_kind") or ""),
                "model_cooldowns_s": model_cd,
            }
        )

    overall = "Healthy"
    states = [r["state"] for r in rows]
    if any(s == "Degraded" for s in states):
        overall = "Degraded"
    if any("cool" in s.lower() for s in states):
        overall = "Cooling down"
    if any(s == "Tool-call errors" for s in states):
        overall = "Tool-call errors"
    if any(s == "Invalid key" for s in states):
        overall = "Invalid key"

    # Last 10 upstream_model values actually used, grouped by logical tier.
    by_tier: dict[str, list[str]] = {}
    for c in reversed(window):
        tier = str(c.get("logical") or "").strip() or "?"
        up = str(c.get("upstream_model") or c.get("model") or "").strip()
        if not up:
            continue
        bucket = by_tier.setdefault(tier, [])
        if len(bucket) >= 10:
            continue
        stamp = ""
        if c.get("latency_ms") is not None:
            stamp = f" {c['latency_ms']}ms"
        status = int(c.get("status") or 0)
        bucket.append(f"{up}[{status}]{stamp}")

    return {
        "overall": overall,
        "last_n": n,
        "window_size": len(window),
        "keys": rows,
        "totals": raw.get("totals") or {},
        "proxy": _proxy_base(),
        "upstream_by_tier": by_tier,
        "tier_stats": raw.get("tier_stats") or {},
    }


def _classify_attempt_outcome(row: dict[str, Any]) -> str:
    """Map one proxy_attempts.jsonl row to a coarse outcome bucket."""
    st = str(row.get("status") or "")
    lim = str(row.get("limit_kind") or "")
    if st in {"ok", "200"}:
        return "ok"
    if st in {"skipped_daily_cooling", "all_keys_cooling"} or (
        "skipped_daily" in st
    ):
        return "skipped_cooling_daily"
    if st in {"skipped_minute_cooling", "skipped_model_cooling", "still_cooling", "primary_wait_exhausted"}:
        return "skipped_cooling"
    if st == "429" or st.startswith("429"):
        if lim == "daily" or "daily" in str(row.get("quota_id") or "").lower():
            return "429_daily"
        if lim == "per_minute" or "minute" in lim:
            return "429_minute"
        return "429_other"
    if st in {"transport_error", "http_503", "http_500", "http_502"} or st.startswith("http_"):
        return "other_error"
    if "error" in st or st in {"transport_error"}:
        return "other_error"
    return f"other:{st or 'unknown'}"


def print_status_since(since_iso: str) -> None:
    """Print attempt counts from .agent/proxy_attempts.jsonl since an ISO timestamp."""
    from collections import Counter

    from agent.proxy.attempt_log import ATTEMPTS_PATH, read_attempts_since

    rows = read_attempts_since(since_iso)
    print(f"proxy attempts since {since_iso}  (file={ATTEMPTS_PATH})")
    print(f"rows: {len(rows)}")
    print()
    print("Column meanings:")
    print("  n              = total attempt rows logged (each upstream try / skip)")
    print("  ok             = upstream returned success (status ok/200)")
    print("  429_minute     = HTTP 429 classified as per-minute quota")
    print("  429_daily      = HTTP 429 classified as daily quota")
    print("  skipped_cool   = no HTTP; model/key already cooling (incl. daily skip)")
    print("  other_err      = transport/5xx/other non-ok failures")
    print("  downgrades     = rows with downgraded=true (not preferred upstream model)")
    print("  models         = upstream_model histogram for this tier")
    if not rows:
        print("(none)")
        return
    by_tier: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_tier.setdefault(str(r.get("tier") or "?"), []).append(r)
    print()
    print(
        f"{'tier':<12} {'n':>4} {'ok':>4} {'429_m':>5} {'429_d':>5} "
        f"{'skip':>5} {'err':>4} {'dg':>4} models"
    )
    print("-" * 100)
    for tier in sorted(by_tier.keys()):
        rs = by_tier[tier]
        outs = Counter(_classify_attempt_outcome(r) for r in rs)
        n_ok = outs.get("ok", 0)
        n_m = outs.get("429_minute", 0)
        n_d = outs.get("429_daily", 0)
        n_skip = outs.get("skipped_cooling_daily", 0) + outs.get("skipped_cooling", 0)
        n_err = sum(c for k, c in outs.items() if k.startswith("other"))
        n_dg = sum(1 for r in rs if r.get("downgraded"))
        models = Counter(str(r.get("upstream_model") or "-") for r in rs)
        model_s = ", ".join(f"{m}×{c}" for m, c in models.most_common(5))
        print(
            f"{tier:<12} {len(rs):>4} {n_ok:>4} {n_m:>5} {n_d:>5} "
            f"{n_skip:>5} {n_err:>4} {n_dg:>4} {model_s}"
        )
    print()
    print("outcome totals:", dict(Counter(_classify_attempt_outcome(r) for r in rows)))
    print()
    print("newest 15:")
    for r in rows[-15:]:
        print(
            f"  {r.get('time')} tier={r.get('tier')} model={r.get('upstream_model')} "
            f"key={r.get('key_label')} status={r.get('status')} outcome={_classify_attempt_outcome(r)} "
            f"ms={r.get('ms')} dg={r.get('downgraded')} ses={r.get('session_id')}"
        )


def print_status_table(data: dict[str, Any] | None = None) -> None:
    try:
        data = data or build_status()
    except Exception as exc:  # noqa: BLE001
        print("proxy: DOWN")
        print(f"proxy unreachable at {_proxy_base()}: {exc}")
        print("Start it with: .\\start-agent.ps1   (or: python -m agent proxy)")
        print(
            "NOTE: no live key health; do not treat log-based capacity below as current quota."
        )
        return
    print("proxy: UP (live)")
    print(f"overall: {data['overall']}  (last {data['last_n']} calls, window={data['window_size']})")
    print(f"proxy: {data.get('proxy')}")
    print()
    print(f"{'key':<10} {'masked':<18} {'state':<22} {'ok':>4} {'fail':>5} {'cd':>4}  last_error")
    print("-" * 100)
    for r in data["keys"]:
        print(
            f"{r['key']:<10} {r['masked']:<18} {r['state']:<22} "
            f"{r['ok']:>4} {r['fail']:>5} {r['cooldown_s']:>4}  {r['last_error']}"
        )
    print()
    print("lifetime totals:", data["totals"])
    print()
    print("downgrades (lifetime on this proxy process):")
    tier_stats = data.get("tier_stats") or {}
    if not tier_stats:
        print("  (none yet)")
    for tier in sorted(tier_stats.keys()):
        ts = tier_stats[tier] or {}
        calls = int(ts.get("calls") or 0)
        dg = int(ts.get("downgraded") or 0)
        to = ts.get("to") or {}
        if dg and to:
            dest = ", ".join(f"{m}×{c}" for m, c in to.items())
            print(f"  {tier}: {calls} calls, {dg} downgraded to {dest}")
        else:
            print(f"  {tier}: {calls} calls, {dg} downgraded")
    print()
    print("upstream_model last≤10 per tier (newest first):")
    by_tier = data.get("upstream_by_tier") or {}
    if not by_tier:
        print("  (no recent calls with logical tier yet)")
    for tier in sorted(by_tier.keys()):
        print(f"  {tier}:")
        for line in by_tier[tier]:
            print(f"    - {line}")
