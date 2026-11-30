"""Daily job digest from allowed public APIs (personal use; attribution required)."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any

from agent.data_paths import (
    decisions_path,
    digest_dir,
    ensure_data_layout,
    job_filters_path,
)
from agent.mcp_store import jobs_add, save_proposal, slugify

USER_AGENT = "MostafaPersonalJobDigest/1.0 (+local; attribution links in digest)"


def _load_filters() -> dict[str, list[str]]:
    ensure_data_layout()
    path = job_filters_path()
    data = json.loads(path.read_text(encoding="utf-8"))
    return {
        "include": [str(x).lower() for x in (data.get("include") or [])],
        "exclude": [str(x).lower() for x in (data.get("exclude") or [])],
    }


def _http_json(url: str, timeout: int = 45) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    return json.loads(raw.decode("utf-8", errors="replace"))


def _blob(job: dict[str, Any]) -> str:
    parts = [
        str(job.get("title") or ""),
        str(job.get("company") or ""),
        str(job.get("description") or ""),
        " ".join(str(t) for t in (job.get("tags") or [])),
        str(job.get("category") or ""),
        str(job.get("budget") or ""),
    ]
    return " ".join(parts).lower()


_FREELANCE_TYPE = re.compile(
    r"(?i)\b(freelance|contractor|contract|part[-\s]?time|project[-\s]?based|gig|hourly)\b"
)
_OUT_OF_SKILL_TITLE = re.compile(
    r"(?i)\b(cloud\s+engineer|it\s+administrator|site\s+reliability|devops|"
    r"sre\b|ios\b|swift\b|android\s+engineer|network\s+admin)\b"
)
_CONFIRMED_ROLE = re.compile(
    r"(?i)\b(python|django|react|telegram|scrap|dashboard|full[-\s]?stack|"
    r"web\s+scrap|automat|rest\s*api|bot)\b"
)


def _employment_ok(job: dict[str, Any]) -> bool:
    """Keep only freelance/contract/part-time/project; exclude if type unknown."""
    blob = " ".join(
        [
            str(job.get("category") or ""),
            " ".join(str(t) for t in (job.get("tags") or [])),
            str(job.get("job_type") or ""),
            str(job.get("title") or ""),
            str(job.get("description") or "")[:500],
        ]
    )
    return bool(_FREELANCE_TYPE.search(blob))


def _score(job: dict[str, Any], include: list[str], exclude: list[str]) -> tuple[float, list[str], list[str]]:
    text = _blob(job)
    hits = [kw for kw in include if kw in text]
    flags = [kw for kw in exclude if kw in text]
    score = float(len(hits)) * 2.0
    if flags:
        score -= float(len(flags)) * 3.0
    if "python" in text:
        score += 1.5
    if "django" in text or "react" in text or "telegram" in text:
        score += 1.0
    title = str(job.get("title") or "")
    if _OUT_OF_SKILL_TITLE.search(title):
        flags.append("out-of-confirmed-skills")
        score = min(score, 4.0)
    elif not _CONFIRMED_ROLE.search(title + " " + text[:400]):
        flags.append("weak-confirmed-skill-match")
        score = min(score, 5.0)
    return score, hits, flags


def fetch_remotive() -> tuple[list[dict[str, Any]], str | None]:
    try:
        data = _http_json("https://remotive.com/api/remote-jobs?category=software-dev&limit=50")
        jobs = []
        for j in data.get("jobs") or []:
            jobs.append(
                {
                    "title": j.get("title") or "",
                    "link": j.get("url") or "",
                    "source": "Remotive",
                    "company": j.get("company_name") or "",
                    "description": re.sub(r"<[^>]+>", " ", str(j.get("description") or ""))[:2500],
                    "tags": list(j.get("tags") or []),
                    "category": j.get("category") or "",
                    "job_type": j.get("job_type") or "",
                    "budget": j.get("salary") or "",
                }
            )
        return jobs, None
    except Exception as exc:  # noqa: BLE001
        return [], f"Remotive fetch failed: {exc}"


def fetch_remoteok() -> tuple[list[dict[str, Any]], str | None]:
    try:
        data = _http_json("https://remoteok.com/api")
        jobs = []
        for j in data:
            if not isinstance(j, dict) or not j.get("id") or j.get("legal"):
                continue
            tags = j.get("tags") or []
            if isinstance(tags, str):
                tags = [tags]
            salary = ""
            if j.get("salary_min") or j.get("salary_max"):
                salary = f"{j.get('salary_min') or '?'}-{j.get('salary_max') or '?'}"
            jobs.append(
                {
                    "title": j.get("position") or j.get("title") or "",
                    "link": j.get("url") or f"https://remoteok.com/remote-jobs/{j.get('id')}",
                    "source": "RemoteOK",
                    "company": j.get("company") or "",
                    "description": re.sub(r"<[^>]+>", " ", str(j.get("description") or ""))[:2500],
                    "tags": list(tags),
                    "category": "",
                    "job_type": " ".join(str(t) for t in tags),
                    "budget": salary,
                }
            )
        return jobs, None
    except Exception as exc:  # noqa: BLE001
        return [], f"RemoteOK fetch failed: {exc}"


def fetch_jobicy() -> tuple[list[dict[str, Any]], str | None]:
    try:
        data = _http_json("https://jobicy.com/api/v2/remote-jobs?count=50&tag=python")
        jobs = []
        for j in data.get("jobs") or []:
            jt = j.get("jobType")
            if isinstance(jt, list):
                jt_s = " ".join(str(x) for x in jt)
            else:
                jt_s = str(jt or "")
            jobs.append(
                {
                    "title": j.get("jobTitle") or "",
                    "link": j.get("url") or "",
                    "source": "Jobicy",
                    "company": j.get("companyName") or "",
                    "description": re.sub(r"<[^>]+>", " ", str(j.get("jobDescription") or ""))[:2500],
                    "tags": list(j.get("jobIndustry") or []) if isinstance(j.get("jobIndustry"), list) else [],
                    "category": jt_s,
                    "job_type": jt_s,
                    "budget": str(j.get("salaryRange") or ""),
                }
            )
        return jobs, None
    except Exception as exc:  # noqa: BLE001
        return [], f"Jobicy fetch failed: {exc}"


def _draft_stub(job: dict[str, Any], rank: int) -> PathLikeStr:
    """Note-only pointer; full drafts must go through /proposal lint loop."""
    title = job["title"] or f"digest-{rank}"
    why = ", ".join(job.get("why_hits") or []) or "keyword match"
    body = f"""# Digest candidate {rank} (NOT a sendable proposal)

Source: {job['source']}. Link: {job['link']}

## Job
{title} @ {job.get('company') or 'n/a'}
{job.get('description','')[:800]}

## Fit
- Score: {job.get('score')}
- Why: {why}
- Red flags: {', '.join(job.get('red_flags') or []) or 'none'}
- Next step: run /proposal on this job text (lint loop required). Do not send this file.
"""
    path = save_proposal(body, f"digest-{slugify(title)}")
    jobs_add(
        title=title,
        status="suggested",
        fit_score=round(float(job.get("score") or 0), 1),
        recommendation="review then /proposal",
        proposal_path=str(path),
        source=str(job.get("source") or "digest"),
        notes=f"digest candidate rank={rank}; link={job.get('link')}",
    )
    return str(path)


# typing alias
PathLikeStr = str


def run_digest(*, extra_pasted: str = "") -> dict[str, Any]:
    ensure_data_layout()
    filters = _load_filters()
    include, exclude = filters["include"], filters["exclude"]

    used: list[str] = []
    skipped: list[str] = [
        "goLance — no automated scrape/login; use email alerts manually (see DECISIONS.md)",
        "Upwork / Fiverr / LinkedIn — excluded (ToS / no scrape)",
        "Arbeitnow — skipped (site terms restrict commercial/public display; unclear for API product use)",
        "OpenCode websearch — not relied on here; digest uses HTTP APIs via python -m agent digest",
    ]
    errors: list[str] = []
    all_jobs: list[dict[str, Any]] = []

    for name, fetcher in (
        ("Remotive", fetch_remotive),
        ("RemoteOK", fetch_remoteok),
        ("Jobicy", fetch_jobicy),
    ):
        batch, err = fetcher()
        if err:
            errors.append(err)
            skipped.append(f"{name} — fetch error this run")
        else:
            used.append(name)
            all_jobs.extend(batch)

    if extra_pasted.strip():
        all_jobs.append(
            {
                "title": "Pasted job (user)",
                "link": "(pasted)",
                "source": "paste",
                "company": "",
                "description": extra_pasted.strip()[:3000],
                "tags": [],
                "category": "",
                "budget": "",
            }
        )
        used.append("paste")

    scored: list[dict[str, Any]] = []
    dropped_type = 0
    for j in all_jobs:
        if not _employment_ok(j):
            dropped_type += 1
            continue
        sc, hits, flags = _score(j, include, exclude)
        if not hits:
            continue
        # Hard drop on exclude keywords (senior/on-site/crypto/etc.)
        hard = [f for f in flags if f not in ("weak-confirmed-skill-match", "out-of-confirmed-skills")]
        if hard:
            continue
        if "out-of-confirmed-skills" in flags:
            continue
        j2 = dict(j)
        j2["score"] = sc
        j2["why_hits"] = hits
        j2["red_flags"] = flags
        scored.append(j2)

    skipped.append(
        f"employment-type filter: dropped {dropped_type} jobs without freelance/contract/part-time/project cues"
    )

    scored.sort(key=lambda x: float(x["score"]), reverse=True)
    top = scored[:10]

    for j in top:
        jobs_add(
            title=j["title"] or "untitled",
            status="suggested",
            fit_score=round(float(j["score"]), 1),
            recommendation="review",
            proposal_path="",
            source=str(j.get("source") or ""),
            notes=f"link={j.get('link')}; hits={','.join(j.get('why_hits') or [])}",
        )

    # Drafts only for score >= 7 and in-skill (max 3)
    draft_paths: list[str] = []
    draftable = [j for j in top if float(j.get("score") or 0) >= 7][:3]
    for i, j in enumerate(draftable, start=1):
        draft_paths.append(_draft_stub(j, i))

    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    out = digest_dir() / f"{day}.md"
    lines = [
        f"# Job digest {day}",
        "",
        f"Generated: {datetime.now(timezone.utc).isoformat()}",
        "",
        "## Sources used",
    ]
    lines.extend([f"- {s}" for s in used] if used else ["- (none)"])
    lines.extend(["", "## Sources skipped / not used"])
    lines.extend([f"- {s}" for s in skipped])
    lines.extend(["", "## Fetch errors"])
    lines.extend([f"- {e}" for e in errors] if errors else ["- none"])
    lines.extend(["", "## Top matches", ""])
    if not top:
        lines.append("(no matches after filters)")
    for i, j in enumerate(top, start=1):
        lines.extend(
            [
                f"### {i}. {j.get('title') or 'untitled'}",
                f"- Link: {j.get('link')}",
                f"- Source: {j.get('source')} (attribution required)",
                f"- Company: {j.get('company') or 'n/a'}",
                f"- Budget: {j.get('budget') or 'unknown'}",
                f"- Why it fits: {', '.join(j.get('why_hits') or [])}",
                f"- Red flags: {', '.join(j.get('red_flags') or []) or 'none'}",
                f"- Keyword score: {j.get('score')}",
                "",
            ]
        )
    lines.append("## Proposal drafts (top 3 stubs — refine with /proposal before send)")
    lines.extend([f"- {p}" for p in draft_paths] if draft_paths else ["- (none)"])
    lines.extend(["", "Never applied or sent by this tool.", ""])
    out.write_text("\n".join(lines), encoding="utf-8")

    # Ensure DECISIONS.md exists with verdicts
    _ensure_decisions()

    return {
        "digest_path": str(out),
        "used": used,
        "skipped": skipped,
        "errors": errors,
        "match_count": len(top),
        "draft_paths": draft_paths,
    }


def _ensure_decisions() -> None:
    path = decisions_path()
    if path.exists() and "Remotive" in path.read_text(encoding="utf-8"):
        return
    path.write_text(
        """# Source decisions (job digest)

- Remotive public API (`/api/remote-jobs`): ALLOW for personal digest with link-back + credit; max ~4 calls/day; do not republish to other job boards.
- RemoteOK public API (`/api`): ALLOW for personal digest with followed link-back + credit Remote OK as source.
- Jobicy public API: ALLOW for personal digest with attribution/link to listing; keep request rate low.
- Arbeitnow API: SKIP — site terms restrict commercial use/public display; unclear whether personal digest is fine; avoid until clarified.
- OpenCode `webfetch`: ALLOW for fetching specific public URLs you already have (docs/job pages); not used as a job board crawler.
- OpenCode `websearch`: CONDITIONAL — needs OpenCode/Go provider or `OPENCODE_ENABLE_EXA`/`OPENCODE_ENABLE_PARALLEL`; do not depend on it for daily digest.
- goLance / Upwork / Fiverr / LinkedIn: DENY automated login/scrape. goLance: use Account Settings → Notifications for email alerts; paste alert text into `/digest` or `/proposal`. No documented public RSS for goLance jobs.
- books.toscrape.com: ALLOW as practice scrape target (site states it is a demo for web scraping).
""",
        encoding="utf-8",
    )
