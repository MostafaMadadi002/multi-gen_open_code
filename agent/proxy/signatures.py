"""Preserve Gemini thought_signature across multi-turn tool calls.

OpenCode's OpenAI-compatible client often drops `extra_content.google.thought_signature`
when echoing assistant tool_calls back. Gemini then returns 400. We cache signatures
from responses and reinject them on the next request.
"""

from __future__ import annotations

import copy
import threading
from typing import Any

_lock = threading.Lock()
# tool_call_id -> thought_signature
_SIG_BY_CALL_ID: dict[str, str] = {}
# Also index by (name, arguments) for ids that change between hops
_SIG_BY_NAME_ARGS: dict[str, str] = {}


def _name_args_key(name: str, arguments: Any) -> str:
    return f"{name}|{arguments if isinstance(arguments, str) else str(arguments)}"


def _extract_sig(obj: dict[str, Any] | None) -> str | None:
    if not isinstance(obj, dict):
        return None
    if isinstance(obj.get("thought_signature"), str):
        return obj["thought_signature"]
    extra = obj.get("extra_content")
    if isinstance(extra, dict):
        google = extra.get("google")
        if isinstance(google, dict) and isinstance(google.get("thought_signature"), str):
            return google["thought_signature"]
    return None


def remember_from_response(data: dict[str, Any]) -> int:
    """Extract thought signatures from a chat.completion response. Returns count saved."""
    saved = 0
    for choice in data.get("choices") or []:
        msg = choice.get("message") or {}
        msg_sig = _extract_sig(msg)
        tool_calls = msg.get("tool_calls") or []
        for tc in tool_calls:
            if not isinstance(tc, dict):
                continue
            tc_id = str(tc.get("id") or "")
            fn = tc.get("function") or {}
            name = str(fn.get("name") or "")
            args = fn.get("arguments")
            sig = _extract_sig(tc) or msg_sig
            if not sig:
                continue
            with _lock:
                if tc_id:
                    _SIG_BY_CALL_ID[tc_id] = sig
                if name:
                    _SIG_BY_NAME_ARGS[_name_args_key(name, args)] = sig
                    # name-only fallback (OpenCode sometimes rewrites args whitespace)
                    _SIG_BY_NAME_ARGS[f"{name}|*"] = sig
            saved += 1
    return saved


def reinject_into_messages(messages: list[Any]) -> tuple[list[Any], int]:
    """Return messages with thought_signature restored on assistant tool_calls."""
    fixed = 0
    out = copy.deepcopy(messages)
    for msg in out:
        if not isinstance(msg, dict):
            continue
        if msg.get("role") != "assistant":
            continue
        tool_calls = msg.get("tool_calls")
        if not tool_calls:
            continue
        for tc in tool_calls:
            if not isinstance(tc, dict):
                continue
            extra = tc.get("extra_content")
            if not isinstance(extra, dict):
                extra = {}
            google = extra.get("google")
            if not isinstance(google, dict):
                google = {}
            if google.get("thought_signature"):
                continue
            tc_id = str(tc.get("id") or "")
            fn = tc.get("function") or {}
            name = str(fn.get("name") or "")
            args = fn.get("arguments")
            with _lock:
                sig = (
                    _SIG_BY_CALL_ID.get(tc_id)
                    or _SIG_BY_NAME_ARGS.get(_name_args_key(name, args))
                    or _SIG_BY_NAME_ARGS.get(f"{name}|*")
                )
            if not sig:
                continue
            google["thought_signature"] = sig
            extra["google"] = google
            tc["extra_content"] = extra
            fixed += 1
    return out, fixed


def disable_gemini_thinking(body: dict[str, Any]) -> dict[str, Any]:
    """Strip fields Gemini OpenAI-compat rejects; do not inject unknown keys.

    Gemini's OpenAI-compatible endpoint returns 400 for top-level
    `thinking_config` / `extra_body`. Signature reinjection is the real fix;
    here we only remove client-side extras that would break upstream.
    """
    payload = copy.deepcopy(body)
    for bad in ("thinking_config", "extra_body", "reasoning_effort"):
        payload.pop(bad, None)
    return payload


def mask_body_for_log(body: dict[str, Any]) -> dict[str, Any]:
    """Deep-copy body for diagnostics without secrets."""
    data = copy.deepcopy(body)
    # nothing should contain api keys in body; still truncate huge fields
    msgs = data.get("messages")
    if isinstance(msgs, list) and len(msgs) > 8:
        data["messages"] = msgs[:3] + [{"role": "system", "content": f"…{len(msgs)-6} msgs omitted…"}] + msgs[-3:]
    return data
