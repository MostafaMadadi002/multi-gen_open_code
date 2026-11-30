"""Board / jobs / profile helpers used by MCP tools and CLI."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agent.data_paths import (
    board_path,
    jobs_path,
    profile_path,
    profile_pending_path,
    proposals_dir,
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _save_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def memory_read() -> str:
    path = profile_path()
    return path.read_text(encoding="utf-8") if path.exists() else "(profile.md missing)"


def memory_propose_update(text: str) -> str:
    path = profile_pending_path()
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    stamp = _now()
    block = f"\n\n## Proposal {stamp}\n\n{text.strip()}\n"
    path.write_text(existing.rstrip() + block, encoding="utf-8")
    return f"Appended proposal to {path} (profile.md untouched)."


def board_list() -> list[dict[str, Any]]:
    data = _load_json(board_path())
    return list(data.get("tasks") or [])


def board_add(
    *,
    title: str,
    assignee: str = "",
    acceptance: str = "",
    priority: str = "medium",
    status: str = "todo",
    notes: str = "",
    evidence_session_id: str | None = None,
) -> dict[str, Any]:
    st = (status or "todo").strip() or "todo"
    if st.lower() == "done":
        require_done_evidence(evidence_session_id)
    data = _load_json(board_path())
    tasks = list(data.get("tasks") or [])
    task = {
        "id": f"task_{uuid.uuid4().hex[:10]}",
        "title": title.strip(),
        "assignee": assignee.strip(),
        "acceptance": acceptance.strip(),
        "priority": priority.strip() or "medium",
        "status": st,
        "notes": notes.strip(),
        "created_at": _now(),
        "updated_at": _now(),
    }
    tasks.append(task)
    data["version"] = int(data.get("version") or 1)
    data["tasks"] = tasks
    _save_json(board_path(), data)
    return task


def _verdict_allows_done(verdict: str) -> bool:
    v = (verdict or "").strip()
    if v.startswith("VERIFIED (strong)") or v.startswith("VERIFIED (weak"):
        return True
    if v == "VERIFIED":
        return True
    return False


def require_done_evidence(evidence_session_id: str | None) -> dict[str, Any]:
    """Load .agent/checks/<id>.json; raise ValueError if not VERIFIED weak/strong."""
    from agent.check import CHECKS_DIR

    sid = (evidence_session_id or "").strip()
    if not sid:
        raise ValueError(
            "board_update status=done requires evidence_session_id "
            "(run check_session first; pass that session id)."
        )
    path = CHECKS_DIR / f"{sid}.json"
    if not path.is_file():
        raise ValueError(
            f"No check report at {path}. Call check_session({sid!r}) first."
        )
    report = json.loads(path.read_text(encoding="utf-8"))
    verdict = str(report.get("verdict") or "")
    if not _verdict_allows_done(verdict):
        raise ValueError(
            f"Rejected status=done: evidence session {sid} verdict is {verdict!r} "
            f"(need VERIFIED strong or VERIFIED weak). Report: {path}"
        )
    return report


def board_update(
    task_id: str,
    *,
    evidence_session_id: str | None = None,
    **fields: Any,
) -> dict[str, Any]:
    data = _load_json(board_path())
    tasks = list(data.get("tasks") or [])
    new_status = fields.get("status")
    if isinstance(new_status, str) and new_status.strip().lower() == "done":
        report = require_done_evidence(evidence_session_id)
        fields = dict(fields)
        fields["evidence_session_id"] = (evidence_session_id or "").strip()
        fields["evidence_verdict"] = str(report.get("verdict") or "")
    for t in tasks:
        if t.get("id") == task_id:
            for k, v in fields.items():
                if v is None or k in ("id", "created_at"):
                    continue
                if isinstance(v, str) and v.strip() == "" and k not in ("notes",):
                    continue
                t[k] = v.strip() if isinstance(v, str) else v
            t["updated_at"] = _now()
            data["tasks"] = tasks
            _save_json(board_path(), data)
            return t
    raise KeyError(f"task not found: {task_id}")


def jobs_list() -> list[dict[str, Any]]:
    data = _load_json(jobs_path())
    return list(data.get("jobs") or [])


def jobs_add(
    *,
    title: str,
    status: str = "drafted",
    fit_score: float | int | None = None,
    recommendation: str = "",
    proposal_path: str = "",
    source: str = "test",
    notes: str = "",
    follow_up_at: str = "",
) -> dict[str, Any]:
    data = _load_json(jobs_path())
    jobs = list(data.get("jobs") or [])
    job = {
        "id": f"job_{uuid.uuid4().hex[:10]}",
        "title": title.strip(),
        "status": status.strip() or "drafted",
        "fit_score": fit_score,
        "recommendation": recommendation.strip(),
        "proposal_path": proposal_path.strip(),
        "source": source.strip() or "test",
        "notes": notes.strip(),
        "follow_up_at": (follow_up_at or "").strip(),
        "created_at": _now(),
        "updated_at": _now(),
    }
    jobs.append(job)
    data["version"] = int(data.get("version") or 1)
    data["jobs"] = jobs
    _save_json(jobs_path(), data)
    return job


_STATUS_ALIASES = {
    "applied": "applied",
    "sent": "applied",
    "replied": "replied",
    "won": "won",
    "lost": "lost",
    "skipped": "skipped",
    "drafted": "drafted",
    "suggested": "suggested",
}


def jobs_set_status(job_id: str, status: str, *, follow_up_at: str = "") -> dict[str, Any]:
    key = status.strip().lower()
    mapped = _STATUS_ALIASES.get(key, key)
    fields: dict[str, Any] = {"status": mapped}
    if follow_up_at.strip():
        fields["follow_up_at"] = follow_up_at.strip()
    elif mapped == "applied" and not follow_up_at:
        # default follow-up +3 days UTC date
        from datetime import timedelta

        fields["follow_up_at"] = (datetime.now(timezone.utc) + timedelta(days=3)).strftime("%Y-%m-%d")
    return jobs_update(job_id, **fields)


def jobs_due(as_of: str | None = None) -> list[dict[str, Any]]:
    """Jobs with follow_up_at on or before as_of (YYYY-MM-DD, default today UTC).

    Excludes status=test and source=test so test contamination never appears as due work.
    """
    day = as_of or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    out = []
    for j in jobs_list():
        if str(j.get("status") or "").strip().lower() == "test":
            continue
        if str(j.get("source") or "").strip().lower() == "test":
            continue
        fu = str(j.get("follow_up_at") or "").strip()
        if not fu:
            continue
        if fu[:10] <= day[:10]:
            out.append(j)
    out.sort(key=lambda x: str(x.get("follow_up_at") or ""))
    return out


def jobs_update(job_id: str, **fields: Any) -> dict[str, Any]:
    data = _load_json(jobs_path())
    jobs = list(data.get("jobs") or [])
    for j in jobs:
        if j.get("id") == job_id:
            for k, v in fields.items():
                if v is None or k in ("id", "created_at"):
                    continue
                # Allow clearing follow_up_at; keep other empty strings skipped except notes
                if (
                    isinstance(v, str)
                    and v.strip() == ""
                    and k not in ("notes", "follow_up_at")
                ):
                    continue
                j[k] = v.strip() if isinstance(v, str) else v
            j["updated_at"] = _now()
            data["jobs"] = jobs
            _save_json(jobs_path(), data)
            return j
    raise KeyError(f"job not found: {job_id}")


def slugify(text: str, max_len: int = 40) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")
    return (s or "job")[:max_len]


def save_proposal(content: str, title: str) -> Path:
    day = datetime.now(timezone.utc).strftime("%Y%m%d")
    path = proposals_dir() / f"{day}-{slugify(title)}.md"
    n = 1
    while path.exists():
        n += 1
        path = proposals_dir() / f"{day}-{slugify(title)}-{n}.md"
    path.write_text(content, encoding="utf-8")
    return path
