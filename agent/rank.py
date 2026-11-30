"""Rank pasted jobs (--- separated) or inbox files; draft only score>=7 (max 5)."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agent.data_paths import digest_dir, ensure_data_layout, profile_path
from agent.mcp_store import jobs_add

_CONFIRMED_SKILL = re.compile(
    r"(?i)\b(python|django|react|telegram|bot|scrap|automat|dashboard|rest\s*api|"
    r"sql|javascript|typescript|full[-\s]?stack|web)\b"
)
_OUT_OF_SKILL = re.compile(
    r"(?i)\b(cloud\s+engineer|it\s+administrator|devops|sre|ios|swift|android|"
    r"wordpress|php\s+only|java\s+only|golang\s+only|rust\s+only|embedded|"
    r"hardware|network\s+admin|sysadmin)\b"
)
_EXCLUDE = re.compile(
    r"(?i)(?<!not\s)(?<!no\s)\b(on[-\s]?site|onsite|senior|5\+\s*years|5\s+years|"
    r"iOS|Swift|WordPress|crypto\s+trading|signals|gambling|adult)\b"
)


def _confirmed_blob() -> str:
    text = profile_path().read_text(encoding="utf-8")
    m = re.search(r"(?is)##\s*CONFIRMED\b(.*?)(?:##\s*Style\b|##\s*NEEDS|\Z)", text)
    return (m.group(1) if m else text).lower()


def split_jobs(text: str) -> list[str]:
    parts = re.split(r"(?m)^\s*---\s*$", text.strip())
    return [p.strip() for p in parts if p.strip()]


def load_inbox() -> list[str]:
    ensure_data_layout()
    inbox = ensure_data_layout() / "inbox" / "jobs"
    inbox.mkdir(parents=True, exist_ok=True)
    out: list[str] = []
    for p in sorted(inbox.glob("*")):
        if p.is_file() and p.suffix.lower() in (".txt", ".md", ""):
            out.append(p.read_text(encoding="utf-8").strip())
    return [x for x in out if x]


def score_job(job_text: str) -> dict[str, Any]:
    confirmed = _confirmed_blob()
    low = job_text.lower()
    title_m = re.search(r"(?im)^(?:title|job)\s*[:#]\s*(.+)$", job_text)
    title = (title_m.group(1).strip() if title_m else job_text.strip().splitlines()[0][:80])
    budget_m = re.search(
        r"(?i)\b(?:budget|rate|pay|salary|hourly)\s*[:=]?\s*([^\n]{3,40})", job_text
    )
    budget = budget_m.group(1).strip() if budget_m else ""

    flags: list[str] = []
    if _EXCLUDE.search(job_text):
        flags.append("exclude-keyword")
    if _OUT_OF_SKILL.search(job_text) and not _CONFIRMED_SKILL.search(job_text):
        flags.append("out-of-confirmed-skills")
    # skill overlap with CONFIRMED
    skill_hits = []
    # Ignore skills mentioned only as uncertainty ("unclear if Telegram…")
    uncertain = bool(re.search(r"(?i)unclear\s+if|maybe|not\s+sure\s+if", low))
    for kw in ("python", "django", "react", "telegram", "scrap", "dashboard", "rest"):
        if kw in low and kw in confirmed:
            if uncertain and kw in ("telegram", "scrap", "dashboard"):
                continue
            skill_hits.append(kw)
    score = float(len(skill_hits)) * 2.0
    if "python" in low and "python" in confirmed:
        score += 1.5
    if "telegram" in low and not uncertain:
        score += 1.5
    if "scrap" in low and not uncertain:
        score += 1.0
    if "django" in low and "react" in low:
        score += 1.5
    if flags:
        score -= 3.0 * len(flags)
    score = max(0.0, min(10.0, score))

    if score >= 7 and not flags:
        rec = "apply"
    elif score >= 5 and not any(f.startswith("out-of") or f == "exclude-keyword" for f in flags):
        rec = "apply with caution"
    else:
        rec = "skip"

    reason = (
        f"skills={','.join(skill_hits) or 'none'}; flags={','.join(flags) or 'none'}"
    )
    return {
        "title": title,
        "score": round(score, 1),
        "recommendation": rec,
        "reason": reason,
        "red_flags": flags,
        "budget": budget,
        "text": job_text,
    }


def run_rank(*, pasted: str = "", draft: bool = False) -> dict[str, Any]:
    """Score jobs. If draft=True, caller/agent should run /proposal for top fits.

    This CLI writes the rank table only; proposal drafts are produced by the
    freelancer agent lint loop when `/rank` command runs in OpenCode.
    """
    ensure_data_layout()
    jobs = split_jobs(pasted) if pasted.strip() else load_inbox()
    ranked = [score_job(j) for j in jobs]
    ranked.sort(key=lambda x: float(x["score"]), reverse=True)

    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    out = digest_dir() / f"{day}-rank.md"
    lines = [
        f"# Rank {day}",
        "",
        "| # | score | rec | title | reason | red flags | budget |",
        "|---|------:|-----|-------|--------|-----------|--------|",
    ]
    for i, j in enumerate(ranked, 1):
        lines.append(
            f"| {i} | {j['score']} | {j['recommendation']} | "
            f"{j['title'][:40].replace('|','/')} | {j['reason'][:50].replace('|','/')} | "
            f"{','.join(j['red_flags']) or '-'} | {j['budget'] or '-'} |"
        )
    lines.append("")
    out.write_text("\n".join(lines), encoding="utf-8")

    for j in ranked:
        jobs_add(
            title=f"[rank] {j['title']}"[:120],
            status="test" if "test" in j["text"].lower() else "suggested",
            fit_score=j["score"],
            recommendation=j["recommendation"],
            proposal_path="",
            source="test" if "test" in j["text"].lower() else "paste",
            notes=f"rank: {j['reason']}; flags={j['red_flags']}",
        )

    to_draft = [
        j
        for j in ranked
        if float(j["score"]) >= 7
        and j["recommendation"] == "apply"
        and not j.get("red_flags")
    ][:5]

    return {
        "rank_path": str(out),
        "ranked": ranked,
        "to_draft": to_draft,
        "draft_count": len(to_draft),
    }
