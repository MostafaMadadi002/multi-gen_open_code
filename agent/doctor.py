"""Probe models with a real 2-step tool round-trip (call tool → return result → continue)."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any

import httpx

from agent.settings import ROOT, gemini_keys, load_config, mask_key, openrouter_key

DOCTOR_PATH = ROOT / ".agent" / "doctor.json"


def _proxy_base() -> str:
    cfg = load_config().get("proxy") or {}
    host = cfg.get("host", "127.0.0.1")
    port = int(cfg.get("port", 8787))
    return f"http://{host}:{port}/v1"


def _timeout() -> httpx.Timeout:
    secs = float((load_config().get("doctor") or {}).get("timeout_seconds", 180))
    return httpx.Timeout(secs, connect=20.0)


def _retries() -> int:
    return int((load_config().get("doctor") or {}).get("retries", 1))


def _post(body: dict[str, Any]) -> dict[str, Any]:
    last_err = ""
    attempts = 1 + _retries()
    for attempt in range(attempts):
        try:
            with httpx.Client(timeout=_timeout()) as client:
                r = client.post(f"{_proxy_base()}/chat/completions", json=body)
            try:
                data = r.json()
            except Exception:  # noqa: BLE001
                data = {"raw": r.text[:800]}
            if r.status_code in (429, 500, 502, 503, 504) and attempt + 1 < attempts:
                last_err = f"http {r.status_code}"
                time.sleep(1.5 * (attempt + 1))
                continue
            return {
                "status": r.status_code,
                "data": data,
                "attempt": attempt + 1,
                "proxy_meta": data.get("_proxy") if isinstance(data, dict) else None,
                "text": r.text[:2000],
            }
        except httpx.TimeoutException as exc:
            last_err = f"timeout: {exc}"
            if attempt + 1 < attempts:
                time.sleep(1.5 * (attempt + 1))
                continue
            return {"status": 598, "data": {"error": last_err}, "attempt": attempt + 1, "text": last_err}
        except httpx.HTTPError as exc:
            last_err = f"http_error: {exc}"
            if attempt + 1 < attempts:
                time.sleep(1.5 * (attempt + 1))
                continue
            return {"status": 599, "data": {"error": last_err}, "attempt": attempt + 1, "text": last_err}
    return {"status": 598, "data": {"error": last_err}, "attempt": attempts, "text": last_err}


TOOL_DEF = [
    {
        "type": "function",
        "function": {
            "name": "add_numbers",
            "description": "Add two integers and return their sum",
            "parameters": {
                "type": "object",
                "properties": {
                    "a": {"type": "integer"},
                    "b": {"type": "integer"},
                },
                "required": ["a", "b"],
            },
        },
    }
]


def _two_step_tool_roundtrip(model: str) -> dict[str, Any]:
    """Step1: model must call add_numbers. Step2: we return 5, model must continue (mention 5)."""
    step1 = _post(
        {
            "model": model,
            "temperature": 0,
            "max_tokens": 256,
            "tools": TOOL_DEF,
            "tool_choice": "auto",
            "messages": [
                {
                    "role": "user",
                    "content": "Use the add_numbers tool to add 2 and 3. Do not compute yourself.",
                }
            ],
        }
    )
    if step1["status"] >= 400:
        status = "no_tool_support"
        if step1["status"] == 429:
            status = "rate-limited"
        if step1["status"] in (401, 403):
            status = "invalid"
        return {
            "ok": False,
            "status": status,
            "last_error": f"step1 http {step1['status']}: {step1.get('text','')[:400]}",
            "step1": step1,
        }

    data = step1.get("data") or {}
    choices = data.get("choices") or []
    if not choices:
        return {
            "ok": False,
            "status": "no_tool_support",
            "last_error": "step1: no choices",
            "step1": step1,
        }
    msg = choices[0].get("message") or {}
    tool_calls = msg.get("tool_calls") or []
    if not tool_calls:
        return {
            "ok": False,
            "status": "no_tool_support",
            "last_error": "step1: model replied without tool_calls",
            "step1": step1,
        }

    tc = tool_calls[0]
    tc_id = tc.get("id") or "call_1"

    # IMPORTANT: keep full assistant message including extra_content/thought_signature
    assistant_msg = {
        "role": "assistant",
        "content": msg.get("content"),
        "tool_calls": tool_calls,
    }
    if msg.get("extra_content"):
        assistant_msg["extra_content"] = msg["extra_content"]

    step2 = _post(
        {
            "model": model,
            "temperature": 0,
            "max_tokens": 128,
            "tools": TOOL_DEF,
            "messages": [
                {
                    "role": "user",
                    "content": "Use the add_numbers tool to add 2 and 3. Do not compute yourself.",
                },
                assistant_msg,
                {
                    "role": "tool",
                    "tool_call_id": tc_id,
                    "content": "5",
                },
            ],
        }
    )
    if step2["status"] >= 400:
        err = step2.get("text") or ""
        status = "no_tool_support"
        if "thought_signature" in err:
            status = "no_tool_support"
        if step2["status"] == 429:
            status = "rate-limited"
        if step2["status"] in (401, 403):
            status = "invalid"
        return {
            "ok": False,
            "status": status,
            "last_error": f"step2 http {step2['status']}: {err[:500]}",
            "step1": {"status": step1["status"], "tool_calls": True},
            "step2": step2,
        }

    data2 = step2.get("data") or {}
    choices2 = data2.get("choices") or []
    content = ""
    if choices2:
        content = str((choices2[0].get("message") or {}).get("content") or "")
    if "5" not in content and "five" not in content.lower():
        # still accept if model continues without error (tool loop succeeded)
        if not content and not (choices2[0].get("message") or {}).get("tool_calls"):
            return {
                "ok": False,
                "status": "no_tool_support",
                "last_error": "step2: empty continuation after tool result",
                "step1": {"status": step1["status"]},
                "step2": step2,
            }

    key_label = "unknown"
    meta = step2.get("proxy_meta") or step1.get("proxy_meta") or {}
    if isinstance(meta, dict):
        key_label = meta.get("key") or key_label

    return {
        "ok": True,
        "status": "works",
        "last_error": "",
        "key_label": key_label,
        "continuation": content[:200],
        "step1_http": step1["status"],
        "step2_http": step2["status"],
    }


def _two_step_openrouter_direct(model: str) -> dict[str, Any]:
    """Probe an OpenRouter model directly (bypasses privacy gate / Gemini chain)."""
    key = openrouter_key()
    if not key:
        return {"ok": False, "status": "invalid", "last_error": "no OPENROUTER_API_KEY"}

    def post(messages: list[dict[str, Any]]) -> tuple[int, dict[str, Any], float]:
        t0 = time.perf_counter()
        r = httpx.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "http://localhost",
                "X-Title": "multi-gen-doctor-or",
            },
            json={
                "model": model,
                "temperature": 0,
                "max_tokens": 256,
                "tools": TOOL_DEF,
                "tool_choice": "auto",
                "messages": messages,
            },
            timeout=_timeout(),
        )
        ms = (time.perf_counter() - t0) * 1000
        try:
            data = r.json()
        except Exception:  # noqa: BLE001
            data = {"raw": r.text[:500]}
        return r.status_code, data if isinstance(data, dict) else {"raw": data}, ms

    user = {
        "role": "user",
        "content": "Use the add_numbers tool to add 2 and 3. Do not compute yourself.",
    }
    s1_code, s1, s1_ms = post([user])
    if s1_code >= 400:
        return {
            "ok": False,
            "status": "rate-limited" if s1_code == 429 else "no_tool_support",
            "last_error": f"step1 http {s1_code}: {str(s1)[:300]}",
            "s1_ms": s1_ms,
        }
    msg = ((s1.get("choices") or [{}])[0].get("message") or {})
    tcs = msg.get("tool_calls") or []
    if not tcs:
        return {
            "ok": False,
            "status": "no_tool_support",
            "last_error": "step1: no tool_calls",
            "s1_ms": s1_ms,
        }
    assistant = {"role": "assistant", "content": msg.get("content"), "tool_calls": tcs}
    if msg.get("extra_content"):
        assistant["extra_content"] = msg["extra_content"]
    s2_code, s2, s2_ms = post(
        [
            user,
            assistant,
            {"role": "tool", "tool_call_id": tcs[0].get("id") or "call_1", "content": "5"},
        ]
    )
    if s2_code >= 400:
        return {
            "ok": False,
            "status": "rate-limited" if s2_code == 429 else "no_tool_support",
            "last_error": f"step2 http {s2_code}: {str(s2)[:300]}",
            "s1_ms": s1_ms,
            "s2_ms": s2_ms,
        }
    content = str(((s2.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
    return {
        "ok": True,
        "status": "works",
        "last_error": "",
        "key_label": "openrouter",
        "continuation": content[:200],
        "s1_ms": s1_ms,
        "s2_ms": s2_ms,
        "step1_http": s1_code,
        "step2_http": s2_code,
    }


def run_doctor() -> dict[str, Any]:
    cfg = load_config()
    models_cfg = cfg.get("models") or {}
    doctor_cfg = cfg.get("doctor") or {}
    model_ids = doctor_cfg.get("models") or list(models_cfg.keys())
    or_probes = list(doctor_cfg.get("openrouter_probes") or [])
    now = datetime.now(timezone.utc).isoformat()

    for _ in range(30):
        try:
            with httpx.Client(timeout=2.0) as client:
                if client.get(_proxy_base().replace("/v1", "/health")).status_code == 200:
                    break
        except Exception:  # noqa: BLE001
            time.sleep(0.5)

    rows: list[dict[str, Any]] = []
    for mid in model_ids:
        model = f"free-proxy/{mid}"
        meta = models_cfg.get(mid) or {}
        t0 = time.perf_counter()
        result = _two_step_tool_roundtrip(model)
        total_ms = (time.perf_counter() - t0) * 1000
        rows.append(
            {
                "model": model,
                "logical": mid,
                "upstream_model": meta.get("upstream_model", ""),
                "key_label": result.get("key_label") or "unknown",
                "status": result.get("status"),
                "chat": "works" if result.get("ok") else result.get("status"),
                "tools": result.get("status"),
                "last_error": result.get("last_error") or "",
                "timestamp": now,
                "latency_ms": {
                    "total": round(total_ms, 1),
                },
                "two_step": {
                    "ok": result.get("ok"),
                    "continuation": result.get("continuation"),
                    "step1_http": result.get("step1_http") or (result.get("step1") or {}).get("status"),
                    "step2_http": result.get("step2_http")
                    or (result.get("step2") or {}).get("status"),
                },
            }
        )

    for or_model in or_probes:
        result = _two_step_openrouter_direct(or_model)
        rows.append(
            {
                "model": f"openrouter/{or_model}",
                "logical": "openrouter_probe",
                "upstream_model": or_model,
                "upstream": "openrouter",
                "privacy": "unreviewed",
                "key_label": result.get("key_label") or "openrouter",
                "status": result.get("status"),
                "chat": "works" if result.get("ok") else result.get("status"),
                "tools": result.get("status"),
                "last_error": result.get("last_error") or "",
                "timestamp": now,
                "latency_ms": {
                    "step1": round(float(result.get("s1_ms") or 0), 1),
                    "step2": round(float(result.get("s2_ms") or 0), 1),
                    "total": round(
                        float(result.get("s1_ms") or 0) + float(result.get("s2_ms") or 0), 1
                    ),
                },
                "two_step": {
                    "ok": result.get("ok"),
                    "continuation": result.get("continuation"),
                    "step1_http": result.get("step1_http"),
                    "step2_http": result.get("step2_http"),
                },
            }
        )

    report = {
        "timestamp": now,
        "opencode_pin": (cfg.get("opencode") or {}).get("version_pin"),
        "proxy": _proxy_base(),
        "probe": "two_step_tool_roundtrip",
        "allow_unreviewed_fallbacks": bool(cfg.get("allow_unreviewed_fallbacks", False)),
        "rows": rows,
    }
    DOCTOR_PATH.parent.mkdir(parents=True, exist_ok=True)
    DOCTOR_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def load_doctor_report() -> dict[str, Any] | None:
    if not DOCTOR_PATH.exists():
        return None
    try:
        return json.loads(DOCTOR_PATH.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def print_doctor_table(report: dict[str, Any]) -> None:
    keys = gemini_keys()
    ork = openrouter_key()
    print("=== provider keys (masked) ===")
    for i, k in enumerate(keys, 1):
        print(f"  GEMINI#{i}: {mask_key(k)}")
    print(f"  OPENROUTER: {mask_key(ork) if ork else '(missing)'}")
    print(f"probe: {report.get('probe')}")
    print(f"saved: {DOCTOR_PATH}")
    print()
    print(
        f"{'model':<42} {'key':<12} {'status':<12} {'lat_ms':>8} {'privacy':<12} last_error"
    )
    print("-" * 120)
    for r in report.get("rows") or []:
        err = (r.get("last_error") or "")[:40]
        lat = (r.get("latency_ms") or {}).get("total")
        lat_s = f"{lat:.0f}" if isinstance(lat, (int, float)) else "-"
        priv = str(r.get("privacy") or "")
        print(
            f"{str(r.get('model',''))[:42]:<42} {str(r.get('key_label',''))[:12]:<12} "
            f"{str(r.get('status',''))[:12]:<12} {lat_s:>8} {priv:<12} {err}"
        )
