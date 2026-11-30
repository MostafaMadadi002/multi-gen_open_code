"""Strict job-lint: every fact must appear in a saved source file."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from agent.data_paths import agent_data_dir, ensure_data_layout, job_filters_path


def sources_dir() -> Path:
    p = ensure_data_layout() / "outputs" / "sources"
    p.mkdir(parents=True, exist_ok=True)
    return p


def inbox_jobs_dir() -> Path:
    p = ensure_data_layout() / "inbox" / "jobs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


def _contains(hay: str, needle: str) -> bool:
    if not needle or not needle.strip():
        return False
    return _norm(needle) in _norm(hay)


_ESTIMATE_RE = re.compile(
    r"\b(estimated|estimate|approx(?:imate(?:ly)?)?|roughly|around)\b",
    re.I,
)


def _parse_date(s: str) -> datetime | None:
    s = (s or "").strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    # ISO
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def load_filters() -> dict[str, Any]:
    path = job_filters_path()
    data = json.loads(path.read_text(encoding="utf-8"))
    data.setdefault("include", [])
    data.setdefault("exclude", [])
    data.setdefault(
        "exclude_roles",
        [
            "solidity",
            "smart contract",
            "blockchain engineer",
            "protocol engineer",
            "growth",
            "business development",
            "bd ",
            "marketing",
            "product manager",
            "translation",
            "linguist",
            "localization",
            "director",
            "senior",
            "3+ years",
            "3 years",
            "full-time",
            "full time",
            "on-site",
            "onsite",
            "trading signal",
            "gambling",
            "adult",
        ],
    )
    data.setdefault("max_budget_usd", 5000)
    data.setdefault("prefer_small_project", True)
    return data


def filter_job(job: dict[str, Any]) -> tuple[bool, str]:
    """Return (ok, reason). Exclude mismatches even if lint would pass."""
    f = load_filters()
    blob = " ".join(
        str(job.get(k) or "")
        for k in ("title", "description", "tags", "notes", "text")
    ).lower()
    for ex in f.get("exclude_roles") or []:
        if ex.lower() in blob:
            return False, f"exclude_roles match: {ex}"
    for ex in f.get("exclude") or []:
        if ex.lower() in blob:
            return False, f"exclude match: {ex}"
    includes = [x.lower() for x in (f.get("include") or [])]
    if includes and not any(x in blob for x in includes):
        return False, "no include-skill match (python/django/react/telegram/scraping/automation/dashboard/REST)"
    return True, "ok"


def lint_job(job: dict[str, Any]) -> dict[str, Any]:
    """
    Required job keys: id, url, source_path, title, budget, date, payment
    budget/date/payment may be the literal string 'not stated'.
    """
    rules: list[dict[str, Any]] = []
    jid = str(job.get("id") or "").strip() or "unknown"
    url = str(job.get("url") or "").strip()
    source_path = Path(str(job.get("source_path") or "").strip())
    title = str(job.get("title") or "").strip()
    budget = str(job.get("budget") or "").strip()
    date_s = str(job.get("date") or "").strip()
    payment = str(job.get("payment") or "").strip()
    text_extra = str(job.get("text") or "")

    def add(rule: str, ok: bool, detail: str = "") -> None:
        rules.append({"rule": rule, "ok": ok, "detail": detail})

    add("url_present", bool(url), url or "missing url")
    src_ok = source_path.is_file()
    add("source_file_exists", src_ok, str(source_path))
    source_text = ""
    if src_ok:
        source_text = source_path.read_text(encoding="utf-8", errors="replace")
    blob = source_text + "\n" + text_extra

    add("title_in_source", bool(title) and _contains(blob, title), title)
    if budget.lower() == "not stated":
        add("budget_in_source_or_not_stated", True, "not stated")
    else:
        add("budget_in_source_or_not_stated", bool(budget) and _contains(blob, budget), budget)
    if date_s.lower() == "not stated":
        add("date_in_source", False, "date cannot be 'not stated' for listing (need page date within 30d)")
        add("date_within_30_days", False, "no parseable date")
    else:
        add("date_in_source", bool(date_s) and _contains(blob, date_s), date_s)
        dt = _parse_date(date_s)
        if dt is None:
            # try find ISO-like in source near date_s
            add("date_within_30_days", False, f"unparseable date: {date_s}")
        else:
            now = datetime.now(timezone.utc)
            ok = (now - dt) <= timedelta(days=30) and dt <= now + timedelta(days=1)
            add("date_within_30_days", ok, f"date={dt.date().isoformat()} now={now.date().isoformat()}")

    est_hit = bool(_ESTIMATE_RE.search(budget + " " + text_extra + " " + str(job.get("notes") or "")))
    add("no_estimated_numbers", not est_hit, "banned estimate wording near numbers" if est_hit else "ok")

    if payment.lower() == "not stated":
        add("payment_stated_or_not_stated", True, "not stated")
    else:
        add(
            "payment_stated_or_not_stated",
            bool(payment) and _contains(blob, payment),
            payment or "missing",
        )

    overall = "PASS" if all(r["ok"] for r in rules) else "FAIL"
    filt_ok, filt_reason = filter_job(job)
    return {
        "job_id": jid,
        "overall": overall,
        "rules": rules,
        "filter_ok": filt_ok,
        "filter_reason": filt_reason,
        "listable": overall == "PASS" and filt_ok,
    }


def print_job_lint(report: dict[str, Any]) -> None:
    print(f"job: {report.get('job_id')}")
    print(f"overall: {report.get('overall')}")
    print(f"filter: {'PASS' if report.get('filter_ok') else 'FAIL'} ({report.get('filter_reason')})")
    print(f"listable: {report.get('listable')}")
    for r in report.get("rules") or []:
        flag = "PASS" if r["ok"] else "FAIL"
        print(f"  {flag}: {r['rule']} — {r.get('detail')}")
