"""Classify Gemini/OpenRouter 429 bodies: per-minute vs daily quota."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

# Real Gemini Free Tier examples (quotaId):
#   GenerateRequestsPerMinutePerProjectPerModel-FreeTier  → per_minute
#   GenerateRequestsPerDayPerProjectPerModel-FreeTier     → daily
# Also: GenerateContentInputTokensPerModelPerMinute-FreeTier → per_minute

_PER_MIN_RE = re.compile(
    r"(?i)PerMinute|per[_\s-]?minute|requests per minute|tokens per minute"
)
_DAILY_RE = re.compile(
    r"(?i)PerDay|per[_\s-]?day|requests per day|daily (?:quota|limit)|per day limit"
)
_RETRY_IN_RE = re.compile(
    r"(?i)Please retry in\s+(?:(\d+)h)?(?:(\d+)m)?(?:(\d+(?:\.\d+)?)s)?"
)
_RETRY_DELAY_RE = re.compile(r"(?i)^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+(?:\.\d+)?)s)?$")


@dataclass
class QuotaLimit:
    kind: str  # "per_minute" | "daily" | "unknown"
    cooldown_s: float
    quota_id: str = ""
    detail: str = ""
    retry_hint_s: float | None = None


def _parse_duration_parts(h: str | None, m: str | None, s: str | None) -> float | None:
    if not h and not m and not s:
        return None
    total = 0.0
    if h:
        total += float(h) * 3600
    if m:
        total += float(m) * 60
    if s:
        total += float(s)
    return total


def _retry_hint_from_text(text: str) -> float | None:
    m = _RETRY_IN_RE.search(text)
    if not m:
        return None
    return _parse_duration_parts(m.group(1), m.group(2), m.group(3))


def _retry_delay_from_details(details: list[Any]) -> float | None:
    for d in details:
        if not isinstance(d, dict):
            continue
        if "RetryInfo" not in str(d.get("@type") or ""):
            continue
        rd = str(d.get("retryDelay") or "")
        m = _RETRY_DELAY_RE.match(rd.strip())
        if m:
            return _parse_duration_parts(m.group(1), m.group(2), m.group(3))
    return None


def _quota_ids(details: list[Any], message: str) -> list[str]:
    ids: list[str] = []
    for d in details:
        if not isinstance(d, dict):
            continue
        for v in d.get("violations") or []:
            if isinstance(v, dict):
                qid = str(v.get("quotaId") or "")
                desc = str(v.get("description") or "")
                metric = str(v.get("quotaMetric") or "")
                if qid:
                    ids.append(qid)
                if desc:
                    ids.append(desc)
                if metric:
                    ids.append(metric)
    ids.append(message)
    return ids


def classify_429(
    *,
    body_text: str,
    retry_after_header: float | None = None,
    default_per_minute_s: float = 15.0,
    daily_min_s: float = 3600.0,
) -> QuotaLimit:
    """Distinguish Gemini daily vs per-minute 429 when the body exposes quotaId/text."""
    text = body_text or ""
    details: list[Any] = []
    message = text
    try:
        raw = json.loads(text)
        # OpenAI-compat wrapper may be a list/dict
        if isinstance(raw, list) and raw:
            raw = raw[0]
        err = (raw.get("error") if isinstance(raw, dict) else None) or {}
        if isinstance(err, dict):
            message = str(err.get("message") or text)
            details = list(err.get("details") or [])
    except Exception:  # noqa: BLE001
        pass

    blob = " | ".join(_quota_ids(details, message))
    hint = _retry_delay_from_details(details) or _retry_hint_from_text(message)
    if hint is None and retry_after_header is not None:
        hint = float(retry_after_header)

    is_daily = bool(_DAILY_RE.search(blob))
    is_minute = bool(_PER_MIN_RE.search(blob))

    # Prefer daily if both appear (common when model has zero quota on free tier).
    if is_daily and not is_minute:
        kind = "daily"
    elif is_minute and not is_daily:
        kind = "per_minute"
    elif is_daily and is_minute:
        # If retry hint is long (>2m) treat as daily; else per-minute wins for short.
        if hint is not None and hint >= 120:
            kind = "daily"
        else:
            kind = "per_minute"
    else:
        kind = "unknown"

    quota_id = ""
    for d in details:
        if not isinstance(d, dict):
            continue
        for v in d.get("violations") or []:
            if isinstance(v, dict) and v.get("quotaId"):
                quota_id = str(v["quotaId"])
                break

    if kind == "daily":
        cd = hint if hint is not None else daily_min_s
        cd = max(float(cd), float(daily_min_s))
        return QuotaLimit(
            kind="daily",
            cooldown_s=cd,
            quota_id=quota_id,
            detail=f"daily quota ({quota_id or 'detected'}); cool ≥{int(cd)}s",
            retry_hint_s=hint,
        )

    if kind == "per_minute":
        cd = hint if hint is not None else default_per_minute_s
        cd = min(max(float(cd), 15.0), 60.0)
        return QuotaLimit(
            kind="per_minute",
            cooldown_s=cd,
            quota_id=quota_id,
            detail=f"per-minute limit ({quota_id or 'detected'}); cool {int(cd)}s",
            retry_hint_s=hint,
        )

    # Cannot tell apart — short cool, mark unknown.
    cd = hint if hint is not None else default_per_minute_s
    cd = min(max(float(cd), 15.0), 60.0)
    return QuotaLimit(
        kind="unknown",
        cooldown_s=cd,
        quota_id=quota_id,
        detail="429 kind unknown (no PerMinute/PerDay markers); short cool",
        retry_hint_s=hint,
    )
