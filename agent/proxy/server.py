"""OpenAI-compatible proxy: Gemini key rotation + thought_signature fix."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse

from agent.proxy.attempt_log import log_attempt
from agent.proxy.doctor_gate import filter_chain_for_tools
from agent.proxy.quota import classify_429
from agent.proxy.signatures import (
    disable_gemini_thinking,
    mask_body_for_log,
    reinject_into_messages,
    remember_from_response,
)
from agent.proxy.state import STATS
from agent.settings import ROOT, gemini_keys, load_config, openrouter_key

app = FastAPI(title="free-proxy", version="0.1.3")
LAST_400_PATH = ROOT / ".agent" / "proxy_last_400.json"
log = logging.getLogger("free-proxy")


def _session_id_from_request(request: Request, body: dict[str, Any]) -> str | None:
    for h in (
        "x-opencode-session-id",
        "x-session-id",
        "x-sessionid",
        "x-open-code-session",
    ):
        v = request.headers.get(h)
        if v:
            return str(v).strip()
    meta = body.get("metadata") if isinstance(body.get("metadata"), dict) else {}
    for k in ("session_id", "sessionID", "sessionId"):
        if meta.get(k):
            return str(meta[k]).strip()
        if body.get(k):
            return str(body[k]).strip()
    user = str(body.get("user") or "")
    if user.startswith("ses_"):
        return user
    return None


def _persist_attempt(tier: str, session_id: str | None, entry: dict[str, Any]) -> None:
    """Write one attempt row to .agent/proxy_attempts.jsonl."""
    status = entry.get("result") or entry.get("status") or ""
    if entry.get("http_status") is not None:
        status = entry.get("http_status")
    log_attempt(
        tier=tier,
        upstream_model=str(entry.get("upstream_model") or ""),
        key_label=str(entry.get("key") or entry.get("key_label") or ""),
        status=status,
        ms=entry.get("latency_ms"),
        downgraded=bool(entry.get("downgraded")),
        session_id=session_id,
        extra={
            k: v
            for k, v in entry.items()
            if k
            not in {
                "upstream_model",
                "key",
                "key_label",
                "result",
                "status",
                "latency_ms",
                "downgraded",
            }
        },
    )


def _cfg() -> dict[str, Any]:
    return load_config()


def _models_map() -> dict[str, dict[str, Any]]:
    models = _cfg().get("models") or {}
    if isinstance(models, dict):
        return {str(v.get("id", k)): v for k, v in models.items()}
    return {}


def _parse_retry_after(headers: httpx.Headers, default: float) -> float | None:
    ra = headers.get("retry-after")
    if not ra:
        return None
    try:
        return float(ra)
    except ValueError:
        return default


def _upstream_meta(upstream: str) -> dict[str, Any]:
    ups = (_cfg().get("upstreams") or {}).get(upstream) or {}
    return ups if isinstance(ups, dict) else {}


def _resolve_chain(model_name: str) -> list[dict[str, Any]]:
    name = model_name
    if name.startswith("free-proxy/"):
        name = name.split("/", 1)[1]
    models = _models_map()
    if name not in models:
        return [
            {
                "upstream": "gemini",
                "upstream_model": name,
                "logical": name,
                "privacy": "",
                "route_class": "public",
            }
        ]
    m = models[name]
    route_class = str(m.get("route_class") or "public").lower()
    chain = [
        {
            "upstream": m.get("upstream", "gemini"),
            "upstream_model": m["upstream_model"],
            "logical": name,
            "privacy": str(m.get("privacy") or ""),
            "route_class": str(m.get("route_class") or route_class).lower(),
            "allow_unreviewed_fallbacks": bool(
                m.get("allow_unreviewed_fallbacks", _cfg().get("allow_unreviewed_fallbacks", False))
            ),
        }
    ]
    for fb in m.get("fallback") or []:
        chain.append(
            {
                "upstream": fb["upstream"],
                "upstream_model": fb["upstream_model"],
                "logical": name,
                "privacy": str(fb.get("privacy") or ""),
                "route_class": str(fb.get("route_class") or route_class).lower(),
                "allow_unreviewed_fallbacks": bool(
                    m.get("allow_unreviewed_fallbacks", _cfg().get("allow_unreviewed_fallbacks", False))
                ),
            }
        )
    return chain


def _filter_privacy(chain: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    """Filter unreviewed + enforce public/private route classes."""
    global_allow = bool(_cfg().get("allow_unreviewed_fallbacks", False))
    kept: list[dict[str, Any]] = []
    skipped: list[str] = []
    for a in chain:
        route = str(a.get("route_class") or "public").lower()
        up = str(a.get("upstream") or "")
        umeta = _upstream_meta(up)
        up_route = str(umeta.get("route_class") or "public").lower()
        paid_ok = bool(umeta.get("paid_no_training"))

        if route == "private":
            # Private may ONLY use an upstream marked route_class=private or paid_no_training.
            # Unconfigured "local" placeholders are rejected (no silent public fallback).
            ups_cfg = _cfg().get("upstreams") or {}
            if up not in ups_cfg:
                skipped.append(f"private_upstream_not_configured:{up}")
                continue
            if up_route != "private" and not paid_ok:
                skipped.append(f"private_blocked_public_upstream:{up}/{a.get('upstream_model')}")
                continue
            if not str(umeta.get("base_url") or "").strip():
                skipped.append(f"private_upstream_missing_base_url:{up}")
                continue

        allow = bool(a.get("allow_unreviewed_fallbacks", global_allow))
        if str(a.get("privacy") or "") == "unreviewed" and not allow:
            skipped.append(f"privacy_blocked:{a.get('upstream_model')}")
            continue
        kept.append(a)
    return kept, skipped


def _upstream_url(upstream: str) -> str:
    ups = (_cfg().get("upstreams") or {}).get(upstream) or {}
    return str(ups.get("base_url", "")).rstrip("/")


def _save_400(body: dict[str, Any], upstream: str, upstream_model: str, key_label: str, resp_text: str) -> None:
    LAST_400_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "at": datetime.now(timezone.utc).isoformat(),
        "upstream": upstream,
        "upstream_model": upstream_model,
        "key_label": key_label,
        "request": mask_body_for_log(body),
        "response_body": resp_text[:4000],
    }
    LAST_400_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _all_cooling_response(
    logical: str,
    attempt_logs: list[dict[str, Any]],
    total_ms: float,
    *,
    model: str | None = None,
) -> JSONResponse:
    retry_s = max(1, STATS.min_gemini_cooldown(model))
    body = {
        "error": {
            "message": f"All Gemini keys cooling for tier={logical}; retry after {retry_s}s",
            "type": "rate_limit_all_keys_cooling",
            "attempts": attempt_logs,
            "total_ms": round(total_ms, 1),
        }
    }
    return JSONResponse(
        body,
        status_code=429,
        headers={"Retry-After": str(int(retry_s))},
    )


@app.on_event("startup")
def _startup() -> None:
    STATS.set_gemini_keys(gemini_keys())


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "ok": True,
        "bind": "127.0.0.1:" + str((_cfg().get("proxy") or {}).get("port", 8787)),
        **STATS.public(),
    }


@app.get("/v1/status")
def proxy_status(last_n: int = 20) -> dict[str, Any]:
    n = max(1, min(int(last_n), 200))
    return {
        "ok": True,
        "last_n": n,
        "recent": STATS.recent_calls(n),
        "cooldowns": STATS.cooldowns,
        "totals": {
            "ok": STATS.ok,
            "fail": STATS.fail,
            "by_model": dict(STATS.by_model),
            "by_key": dict(STATS.by_key),
            "requests": STATS.requests,
        },
        "keys": STATS.public().get("keys", []),
        "tier_stats": STATS.public().get("tier_stats", {}),
    }


@app.post("/v1/debug/cool_keys")
async def debug_cool_keys(request: Request) -> dict[str, Any]:
    """Local test helper: force-cool all Gemini keys."""
    body = await request.json()
    seconds = float(body.get("seconds", 60))
    detail = str(body.get("detail") or "forced cool (test)")
    STATS.force_cool_all(seconds, detail)
    return {
        "ok": True,
        "seconds": seconds,
        "keys": STATS.public().get("keys", []),
        "min_cooldown_s": STATS.min_gemini_cooldown(),
    }


@app.get("/v1/models")
def list_models() -> dict[str, Any]:
    data = []
    for mid, meta in _models_map().items():
        data.append(
            {
                "id": f"free-proxy/{mid}",
                "object": "model",
                "owned_by": "free-proxy",
                "upstream": meta.get("upstream_model"),
            }
        )
    return {"object": "list", "data": data}


def _sse_from_completion(data: dict[str, Any]) -> bytes:
    chunk = {
        "id": data.get("id") or "chatcmpl-proxy",
        "object": "chat.completion.chunk",
        "created": data.get("created") or 0,
        "model": data.get("model") or "",
        "choices": [],
    }
    choices = data.get("choices") or []
    if choices:
        msg = choices[0].get("message") or {}
        delta: dict[str, Any] = {"role": "assistant"}
        if msg.get("content") is not None:
            delta["content"] = msg.get("content")
        if msg.get("tool_calls"):
            delta["tool_calls"] = msg.get("tool_calls")
        if msg.get("extra_content"):
            delta["extra_content"] = msg.get("extra_content")
        chunk["choices"] = [
            {
                "index": 0,
                "delta": delta,
                "finish_reason": choices[0].get("finish_reason") or "stop",
            }
        ]
    lines = [
        f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n",
        "data: [DONE]\n\n",
    ]
    return "".join(lines).encode("utf-8")


async def _forward_chat(
    body: dict[str, Any],
    upstream: str,
    upstream_model: str,
    api_key: str,
) -> httpx.Response:
    url = f"{_upstream_url(upstream)}/chat/completions"
    payload = dict(body)
    payload["model"] = upstream_model

    if upstream == "gemini" and isinstance(payload.get("messages"), list):
        msgs, fixed = reinject_into_messages(payload["messages"])
        payload["messages"] = msgs
        if fixed:
            STATS.last_switch = f"reinjected {fixed} thought_signature(s)"
        payload = disable_gemini_thinking(payload)
        payload["stream"] = False

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    if upstream == "openrouter":
        headers["HTTP-Referer"] = "http://localhost"
        headers["X-Title"] = "multi-gen-agent-proxy"
    # Aggressive timeouts: rotate keys/models instead of hanging on one Gemini call.
    timeout = httpx.Timeout(12.0, connect=6.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        return await client.post(url, headers=headers, json=payload)


def _order_chain_for_downgrade(
    chain: list[dict[str, Any]], meta: dict[str, Any]
) -> tuple[list[dict[str, Any]], str, float]:
    """Primary first; optional wait; then allow_downgrade_to; then remaining."""
    if not chain:
        return [], "", 0.0
    preferred = str(chain[0].get("upstream_model") or "")
    allow = [str(x) for x in (meta.get("allow_downgrade_to") or [])]
    wait_s = float(meta.get("primary_wait_seconds", 20 if allow else 0))
    primary = [chain[0]]
    downgrade = [a for a in chain[1:] if str(a.get("upstream_model")) in allow]
    rest = [
        a
        for a in chain[1:]
        if str(a.get("upstream_model")) not in allow and a is not chain[0]
    ]
    # Keep order: primary, then explicit downgrades, then other fallbacks
    seen: set[str] = set()
    ordered: list[dict[str, Any]] = []
    for a in primary + downgrade + rest:
        key = f"{a.get('upstream')}:{a.get('upstream_model')}"
        if key in seen:
            continue
        seen.add(key)
        ordered.append(a)
    return ordered, preferred, wait_s


async def _wait_for_healthy_gemini(cap_s: float, model: str | None = None) -> float:
    if cap_s <= 0:
        return 0.0
    deadline = time.perf_counter() + cap_s
    waited = 0.0
    while time.perf_counter() < deadline:
        if STATS.any_gemini_healthy(model):
            return waited * 1000.0
        left = min(STATS.min_gemini_cooldown(model), deadline - time.perf_counter())
        if left <= 0:
            break
        slice_s = min(left, 1.0)
        await asyncio.sleep(slice_s)
        waited += slice_s
    return waited * 1000.0


@app.post("/v1/chat/completions")
async def chat_completions(request: Request) -> Response:
    body = await request.json()
    model = str(body.get("model") or "")
    stream = bool(body.get("stream"))
    chain = _resolve_chain(model)
    logical = model.split("/", 1)[-1] if model.startswith("free-proxy/") else model
    meta = _models_map().get(logical) or {}
    requires_tools = bool(meta.get("requires_tools", logical == "coding"))
    session_id = _session_id_from_request(request, body if isinstance(body, dict) else {})

    chain, privacy_skipped = _filter_privacy(chain)
    chain, doctor_skipped = filter_chain_for_tools(chain, requires_tools=requires_tools)
    chain, preferred, primary_wait_s = _order_chain_for_downgrade(chain, meta)

    proxy_cfg = _cfg().get("proxy") or {}
    default_cd = float(proxy_cfg.get("cooldown_default_seconds", 15))
    STATS.requests += 1
    req_t0 = time.perf_counter()
    attempt_logs: list[dict[str, Any]] = []
    errors: list[str] = list(privacy_skipped) + list(doctor_skipped)
    primary_waited = False

    def _note(entry: dict[str, Any]) -> None:
        attempt_logs.append(entry)
        _persist_attempt(logical, session_id, entry)

    if not chain:
        route_class = str(meta.get("route_class") or "public").lower()
        if route_class == "private":
            return JSONResponse(
                {
                    "error": {
                        "message": (
                            "No private route available. Configure a local model or a provider "
                            "with paid_no_training: true. Refusing to fall back to public free tiers."
                        ),
                        "details": errors,
                        "logical": logical,
                        "route_class": "private",
                    }
                },
                status_code=503,
            )
        return JSONResponse(
            {
                "error": {
                    "message": "No upstream left for this model",
                    "details": errors,
                    "logical": logical,
                }
            },
            status_code=503,
        )

    # Fast path: key-level cool (e.g. forced test) and Gemini-only chain → 429+Retry-After.
    # OpenCode 1.19.5 honors Retry-After; 502 without it storms via uncapped exponential.
    gemini_only = all(a.get("upstream") == "gemini" for a in chain)
    gemini_models = [str(a.get("upstream_model") or "") for a in chain if a.get("upstream") == "gemini"]
    if gemini_only and gemini_models and all(not STATS.any_gemini_healthy(m) for m in gemini_models):
        wait_ms = await _wait_for_healthy_gemini(
            primary_wait_s if not primary_waited else 0, preferred or gemini_models[0]
        )
        primary_waited = True
        if all(not STATS.any_gemini_healthy(m) for m in gemini_models):
            total_ms = (time.perf_counter() - req_t0) * 1000
            retry_model = min(gemini_models, key=lambda m: STATS.min_gemini_cooldown(m))
            _note(
                {
                    "result": "all_keys_cooling",
                    "wait_ms": round(wait_ms, 1),
                    "min_cooldown_s": STATS.min_gemini_cooldown(retry_model),
                }
            )
            log.warning(
                "all keys cooling logical=%s retry_after=%s total_ms=%.0f",
                logical,
                STATS.min_gemini_cooldown(retry_model),
                total_ms,
            )
            return _all_cooling_response(logical, attempt_logs, total_ms, model=retry_model)

    for idx, attempt in enumerate(chain):
        upstream = attempt["upstream"]
        upstream_model = attempt["upstream_model"]
        wait_ms = 0.0
        forced_nonstream = upstream == "gemini"
        is_preferred = upstream_model == preferred
        downgraded = (not is_preferred) and bool(preferred) and upstream_model != preferred

        # Preferred model: wait only for per-minute recovery. Daily → skip wait, next model.
        if idx == 0 and is_preferred and not primary_waited and upstream == "gemini":
            kinds0 = STATS.model_limit_kinds(upstream_model)
            if "daily" in kinds0 and not STATS.any_gemini_healthy(upstream_model):
                primary_waited = True
                errors.append(f"preferred_daily_cooling:{upstream_model}")
                _note(
                    {
                        "upstream": upstream,
                        "upstream_model": upstream_model,
                        "result": "skipped_preferred_daily",
                        "limit_kinds": sorted(kinds0),
                    }
                )
                continue
            wait_ms = await _wait_for_healthy_gemini(primary_wait_s, upstream_model)
            primary_waited = True
            if not STATS.any_gemini_healthy(upstream_model):
                errors.append("primary_still_cooling_after_wait")
                _note(
                    {
                        "upstream": upstream,
                        "upstream_model": upstream_model,
                        "result": "primary_wait_exhausted",
                        "wait_ms": round(wait_ms, 1),
                    }
                )
                continue

        # Build key/upstream attempts. Gemini: rotate ALL healthy keys for THIS model
        # before falling to the next (weaker) model in the chain.
        key_attempts: list[tuple[Any, str, str]] = []
        if upstream == "gemini":
            if not STATS.gemini_keys:
                errors.append("no_gemini_keys")
                continue
            if not STATS.any_gemini_healthy(upstream_model):
                # Per-minute across all keys: brief wait once, then rotate or skip.
                kinds = STATS.model_limit_kinds(upstream_model)
                if "per_minute" in kinds and "daily" not in kinds:
                    extra = await _wait_for_healthy_gemini(
                        min(primary_wait_s, float(proxy_cfg.get("cooldown_wait_cap_seconds", 8))),
                        upstream_model,
                    )
                    wait_ms += extra
                if not STATS.any_gemini_healthy(upstream_model):
                    if "daily" in kinds:
                        skip_result = "skipped_daily_cooling"
                    elif "per_minute" in kinds:
                        skip_result = "skipped_minute_cooling"
                    else:
                        skip_result = "skipped_model_cooling"
                    errors.append(f"{skip_result}:{upstream_model}")
                    _note(
                        {
                            "upstream": upstream,
                            "upstream_model": upstream_model,
                            "key": "",
                            "result": skip_result,
                            "cooldown_left_s": STATS.min_gemini_cooldown(upstream_model),
                            "limit_kinds": sorted(kinds),
                        }
                    )
                    continue
            n_keys = max(1, len(STATS.gemini_keys))
            seen_labels: set[str] = set()
            for _ in range(n_keys):
                ks_try = STATS.pick_gemini(upstream_model)
                if ks_try is None:
                    break
                if ks_try.label in seen_labels:
                    break
                seen_labels.add(ks_try.label)
                key_attempts.append((ks_try, ks_try.key, ks_try.label))
            if not key_attempts:
                errors.append(f"no_healthy_gemini_key:{upstream_model}")
                continue
        elif upstream == "openrouter":
            or_key = openrouter_key()
            if not or_key:
                errors.append("no_openrouter_key")
                continue
            key_attempts.append((None, or_key, "openrouter"))
        else:
            errors.append(f"unknown_upstream:{upstream}")
            continue

        model_done = False
        for ks, api_key, key_label in key_attempts:
            STATS.last_switch = f"{key_label} → {upstream}/{upstream_model}"
            t0 = time.perf_counter()
            try:
                resp = await _forward_chat(body, upstream, upstream_model, api_key)
            except Exception as exc:  # noqa: BLE001
                latency_ms = (time.perf_counter() - t0) * 1000
                msg = f"{upstream} transport error: {exc!r}"
                errors.append(msg)
                STATS.record_call(
                    key=key_label,
                    model=upstream_model,
                    status=599,
                    error=msg,
                    logical=logical,
                    upstream=upstream,
                    latency_ms=latency_ms,
                    wait_ms=wait_ms,
                    client_stream=stream,
                    forced_nonstream=forced_nonstream,
                    downgraded=downgraded,
                    preferred_model=preferred,
                )
                _note(
                    {
                        "upstream": upstream,
                        "upstream_model": upstream_model,
                        "key": key_label,
                        "result": "transport_error",
                        "latency_ms": round(latency_ms, 1),
                        "downgraded": downgraded,
                        "error": repr(exc),
                    }
                )
                if ks is not None:
                    # One hang often means the model is stuck for everyone right now.
                    # Cool this model on ALL keys and move to the next chain model.
                    with STATS.lock:
                        for kstate in STATS.gemini_keys:
                            kstate.mark_rate_limited(
                                60.0,
                                msg,
                                kind="per_minute",
                                jitter=False,
                                model=upstream_model,
                            )
                    break
                continue

            latency_ms = (time.perf_counter() - t0) * 1000

            if resp.status_code == 429:
                ra = _parse_retry_after(resp.headers, default_cd)
                q = classify_429(
                    body_text=resp.text,
                    retry_after_header=ra,
                    default_per_minute_s=default_cd,
                )
                detail = f"429 {q.kind} from {upstream}/{upstream_model}: {q.detail}"
                errors.append(detail)
                STATS.record_call(
                    key=key_label,
                    model=upstream_model,
                    status=429,
                    error=detail,
                    logical=logical,
                    upstream=upstream,
                    latency_ms=latency_ms,
                    wait_ms=wait_ms,
                    client_stream=stream,
                    forced_nonstream=forced_nonstream,
                    downgraded=downgraded,
                    preferred_model=preferred,
                    limit_kind=q.kind,
                )
                _note(
                    {
                        "upstream": upstream,
                        "upstream_model": upstream_model,
                        "key": key_label,
                        "result": "429",
                        "limit_kind": q.kind,
                        "quota_id": q.quota_id,
                        "cooldown_s": q.cooldown_s,
                        "latency_ms": round(latency_ms, 1),
                        "wait_ms": round(wait_ms, 1),
                        "downgraded": False,
                    }
                )
                if ks is not None:
                    # Always attach model so per-minute cool is per-key+model (rotate keys).
                    ks.mark_rate_limited(
                        q.cooldown_s,
                        detail,
                        kind=q.kind,
                        jitter=(q.kind != "daily"),
                        model=upstream_model,
                    )
                    STATS.last_switch = f"{q.kind} {key_label}; cooling {int(q.cooldown_s)}s"
                log.info(
                    "429 classified kind=%s quota_id=%s cool=%ss key=%s model=%s next=next_key",
                    q.kind,
                    q.quota_id,
                    int(q.cooldown_s),
                    key_label,
                    upstream_model,
                )
                # Always try next key for same model (keys are separate Gemini projects).
                continue

            if resp.status_code in (401, 403):
                detail = f"{resp.status_code} invalid/forbidden for {key_label}"
                errors.append(detail)
                STATS.record_call(
                    key=key_label,
                    model=upstream_model,
                    status=resp.status_code,
                    error=detail,
                    logical=logical,
                    upstream=upstream,
                    latency_ms=latency_ms,
                    wait_ms=wait_ms,
                    client_stream=stream,
                    forced_nonstream=forced_nonstream,
                    preferred_model=preferred,
                )
                if ks is not None:
                    ks.mark_invalid(detail)
                continue

            if resp.status_code >= 400:
                detail = f"{resp.status_code} {resp.text[:500]}"
                errors.append(detail)
                _save_400(body, upstream, upstream_model, key_label, resp.text)
                STATS.record_call(
                    key=key_label,
                    model=upstream_model,
                    status=resp.status_code,
                    error=detail,
                    logical=logical,
                    upstream=upstream,
                    latency_ms=latency_ms,
                    wait_ms=wait_ms,
                    client_stream=stream,
                    forced_nonstream=forced_nonstream,
                    preferred_model=preferred,
                )
                _note(
                    {
                        "upstream": upstream,
                        "upstream_model": upstream_model,
                        "key": key_label,
                        "result": f"http_{resp.status_code}",
                        "latency_ms": round(latency_ms, 1),
                    }
                )
                if ks is not None:
                    body_l = resp.text.lower()
                    soft_busy = resp.status_code in (503, 529) or "high demand" in body_l or "unavailable" in body_l
                    if "thought_signature" in resp.text:
                        ks.mark_error(
                            f"tool-call errors: thought_signature missing ({upstream_model})",
                            cooldown=5,
                        )
                    elif soft_busy:
                        # Model overloaded on this key — cool ONLY this model, try next key.
                        ks.mark_rate_limited(
                            30.0,
                            detail,
                            kind="per_minute",
                            jitter=False,
                            model=upstream_model,
                        )
                    else:
                        ks.mark_error(detail, cooldown=8)
                continue

            # Success — fall through to shared response handling below.
            model_done = True
            break

        if not model_done:
            continue

        if ks is not None:
            ks.mark_success()
        # Capture token usage when upstream returns it (OpenAI-style or Gemini usageMetadata)
        usage_extra: dict[str, Any] = {}
        data_pre: Any = None
        try:
            data_pre = resp.json()
            uj = data_pre if isinstance(data_pre, dict) else {}
            u = uj.get("usage") if isinstance(uj, dict) else None
            if isinstance(u, dict):
                if u.get("prompt_tokens") is not None:
                    usage_extra["input_tokens"] = int(u["prompt_tokens"])
                if u.get("completion_tokens") is not None:
                    usage_extra["output_tokens"] = int(u["completion_tokens"])
                usage_extra["usage"] = {
                    k: u[k]
                    for k in ("prompt_tokens", "completion_tokens", "total_tokens")
                    if k in u
                }
            meta = uj.get("usageMetadata") if isinstance(uj, dict) else None
            if isinstance(meta, dict):
                if meta.get("promptTokenCount") is not None:
                    usage_extra["input_tokens"] = int(meta["promptTokenCount"])
                if meta.get("candidatesTokenCount") is not None:
                    usage_extra["output_tokens"] = int(meta["candidatesTokenCount"])
        except Exception:
            data_pre = None
        STATS.record_call(
            key=key_label,
            model=upstream_model,
            status=resp.status_code,
            error="",
            logical=logical,
            upstream=upstream,
            latency_ms=latency_ms,
            wait_ms=wait_ms,
            client_stream=stream,
            forced_nonstream=forced_nonstream,
            downgraded=downgraded,
            preferred_model=preferred,
        )
        _note(
            {
                "upstream": upstream,
                "upstream_model": upstream_model,
                "key": key_label,
                "result": "ok",
                "latency_ms": round(latency_ms, 1),
                "wait_ms": round(wait_ms, 1),
                "forced_nonstream": forced_nonstream,
                "client_stream": stream,
                "downgraded": downgraded,
                "preferred_model": preferred,
                **usage_extra,
            }
        )
        total_ms = (time.perf_counter() - req_t0) * 1000
        log.info(
            "chat logical=%s total_ms=%.0f downgraded=%s attempts=%s",
            logical,
            total_ms,
            downgraded,
            json.dumps(attempt_logs, ensure_ascii=False),
        )

        try:
            data = data_pre if data_pre is not None else resp.json()
        except json.JSONDecodeError:
            if stream:
                return StreamingResponse(
                    resp.aiter_bytes(),
                    media_type=resp.headers.get("content-type", "text/event-stream"),
                    status_code=resp.status_code,
                )
            return Response(content=resp.content, status_code=resp.status_code)

        if isinstance(data, dict):
            remember_from_response(data)
            data["model"] = f"free-proxy/{attempt['logical']}"
            data["_proxy"] = {
                "upstream": upstream,
                "upstream_model": upstream_model,
                "key": key_label,
                "reinjected": STATS.last_switch,
                "latency_ms": round(latency_ms, 1),
                "wait_ms": round(wait_ms, 1),
                "total_ms": round(total_ms, 1),
                "forced_nonstream": forced_nonstream,
                "downgraded": downgraded,
                "preferred_model": preferred,
                "attempts": attempt_logs,
            }

        if stream and upstream == "gemini":
            return Response(
                content=_sse_from_completion(data if isinstance(data, dict) else {}),
                media_type="text/event-stream",
                status_code=200,
            )
        if stream:
            return StreamingResponse(
                resp.aiter_bytes(),
                media_type=resp.headers.get("content-type", "text/event-stream"),
                status_code=resp.status_code,
            )
        return JSONResponse(data, status_code=resp.status_code)

    # Exhausted chain: if still all cooling on every Gemini model in chain → 429; else 502
    total_ms = (time.perf_counter() - req_t0) * 1000
    if gemini_only and gemini_models and all(not STATS.any_gemini_healthy(m) for m in gemini_models):
        retry_model = min(gemini_models, key=lambda m: STATS.min_gemini_cooldown(m))
        return _all_cooling_response(logical, attempt_logs, total_ms, model=retry_model)

    log.warning(
        "chat FAILED logical=%s total_ms=%.0f attempts=%s errors=%s",
        logical,
        total_ms,
        json.dumps(attempt_logs, ensure_ascii=False),
        errors[-5:],
    )
    return JSONResponse(
        {
            "error": {
                "message": "All upstream attempts failed",
                "details": errors[-5:],
                "attempts": attempt_logs,
                "total_ms": round(total_ms, 1),
                "proxy": STATS.public(),
                "last_400_file": str(LAST_400_PATH),
            }
        },
        status_code=502,
    )


def main() -> None:
    import uvicorn

    host = "127.0.0.1"
    port = int((_cfg().get("proxy") or {}).get("port", 8787))
    STATS.set_gemini_keys(gemini_keys())
    logging.basicConfig(level=logging.INFO, format="%(levelname)s:%(name)s:%(message)s")
    uvicorn.run(
        "agent.proxy.server:app",
        host=host,
        port=port,
        reload=False,
        log_level="info",
    )


if __name__ == "__main__":
    main()
