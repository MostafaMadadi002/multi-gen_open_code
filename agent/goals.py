"""Goal runner state machine (disk-backed under agent-data/goals/<id>/).

Hard gate: milestone/goal DONE is impossible unless runnable checks were executed
by the runner, check_session is VERIFIED*, and manual checks are user-approved.
"""

from __future__ import annotations

import json
import re
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agent.data_paths import agent_data_dir, ensure_data_layout
from agent.goal_checks import (
    CHECKS_FENCE_RE,
    CheckValidationError,
    DEFAULT_TIMEOUT_S,
    LEGACY_FENCE_RE,
    render_checks_fence,
    require_test_for_code_milestone,
    validate_checks_list,
    validate_contract_md_text,
)

STATES = (
    "DRAFT_CONTRACT",
    "WAITING_APPROVAL",
    "RUNNING",
    "VERIFYING",
    "DONE",
    "BLOCKED",
    "WAITING_FEEDBACK",
    "WAITING_QUOTA",
)

DEFAULT_MAX_CYCLES_PER_TASK = 5
DEFAULT_MAX_TOTAL_CYCLES = 30
DEFAULT_CHECK_TIMEOUT_S = DEFAULT_TIMEOUT_S
# /target goals get higher budgets by default (big multi-milestone work).
TARGET_MAX_CYCLES_PER_TASK = 5
TARGET_MAX_TOTAL_CYCLES = 40


class GoalGateError(ValueError):
    """Raised when mark-done / DONE is refused by the hard gate."""


def goals_root() -> Path:
    ensure_data_layout()
    p = agent_data_dir() / "goals"
    p.mkdir(parents=True, exist_ok=True)
    (p / "briefs").mkdir(parents=True, exist_ok=True)
    return p


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _slug(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", (text or "goal").strip().lower()).strip("-")
    return (s[:48] or "goal")


def goal_dir(goal_id: str) -> Path:
    return goals_root() / goal_id


def state_path(goal_id: str) -> Path:
    return goal_dir(goal_id) / "state.json"


def contract_path(goal_id: str) -> Path:
    return goal_dir(goal_id) / "CONTRACT.md"


def changelog_path(goal_id: str) -> Path:
    return goal_dir(goal_id) / "CHANGELOG.md"


def _load(goal_id: str) -> dict[str, Any]:
    path = state_path(goal_id)
    if not path.is_file():
        raise FileNotFoundError(f"goal not found: {goal_id}")
    st = json.loads(path.read_text(encoding="utf-8"))
    from agent.goal_integrity import GoalIntegrityError, verify_state

    try:
        verify_state(st, require_signed=False)
    except GoalIntegrityError:
        raise
    return st


def assert_done_invariants(st: dict[str, Any]) -> None:
    """DONE is impossible while any milestone unfinished or runnable check failed."""
    ms = st.get("milestones") or []
    unfinished = [
        f"{i}:{m.get('title')}" for i, m in enumerate(ms) if not m.get("done")
    ]
    if unfinished:
        raise GoalGateError(
            f"REFUSED: cannot set state=DONE while milestones not done: {unfinished}"
        )
    check_runs = st.get("check_runs") or {}
    for i, m in enumerate(ms):
        run = check_runs.get(str(i))
        if not run:
            raise GoalGateError(
                f"REFUSED: cannot set state=DONE; no goal_run_checks for milestone {i}"
            )
        failed = [
            r.get("id")
            for r in (run.get("results") or [])
            if r.get("type") == "runnable" and not r.get("passed")
        ]
        if failed or not run.get("all_passed"):
            raise GoalGateError(
                f"REFUSED: cannot set state=DONE; runnable checks failed on milestone {i}: {failed}"
            )
        pending = [
            r.get("id")
            for r in (run.get("results") or [])
            if r.get("type") == "manual" and not r.get("passed")
        ]
        if pending:
            raise GoalGateError(
                f"REFUSED: cannot set state=DONE; manual checks awaiting user CLI approve: {pending}"
            )


def _save(state: dict[str, Any]) -> dict[str, Any]:
    from agent.goal_integrity import prev_hash_from_file, seal_state

    gid = state["id"]
    d = goal_dir(gid)
    d.mkdir(parents=True, exist_ok=True)
    state["updated_at"] = _now()
    # always scrub dirty results before persist
    state["results"] = scrub_dirty_results(state.get("results") or [])
    if state.get("state") == "DONE":
        assert_done_invariants(state)
    previous = None
    sp = state_path(gid)
    if sp.is_file():
        try:
            previous = json.loads(sp.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            previous = None
    # Drop old seal before hashing current payload; chain links to previous content_hash.
    state.pop("_integrity", None)
    seal_state(state, prev_hash=prev_hash_from_file(previous))
    sp.write_text(
        json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return state


def scrub_dirty_results(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop / neutralize passed=True entries with empty evidence_session_id."""
    cleaned: list[dict[str, Any]] = []
    for r in results:
        if not isinstance(r, dict):
            continue
        passed = bool(r.get("passed"))
        evid = str(r.get("check_session_id") or r.get("evidence_session_id") or "").strip()
        if passed and not evid:
            dirty = dict(r)
            dirty["passed"] = False
            dirty["scrubbed"] = True
            dirty["scrub_reason"] = "passed=True with empty evidence_session_id"
            cleaned.append(dirty)
            continue
        cleaned.append(r)
    return cleaned


def goal_create(
    title: str,
    request_type: str = "BUILD_DEMO",
    *,
    max_cycles_per_task: int = DEFAULT_MAX_CYCLES_PER_TASK,
    max_total_cycles: int = DEFAULT_MAX_TOTAL_CYCLES,
    target: str = "",
    acceptance: str = "",
    project_dir: str = "",
) -> dict[str, Any]:
    ensure_data_layout()
    day = datetime.now(timezone.utc).strftime("%Y%m%d")
    gid = f"{day}-{_slug(title)}-{uuid.uuid4().hex[:6]}"
    tgt = (target or "").strip()
    acc = (acceptance or "").strip()
    # /target-style goals: larger cycle budget so manager keeps going.
    if tgt and max_total_cycles == DEFAULT_MAX_TOTAL_CYCLES:
        max_total_cycles = TARGET_MAX_TOTAL_CYCLES
    if tgt and max_cycles_per_task == DEFAULT_MAX_CYCLES_PER_TASK:
        max_cycles_per_task = TARGET_MAX_CYCLES_PER_TASK
    state = {
        "id": gid,
        "title": title,
        "request_type": request_type,
        "state": "DRAFT_CONTRACT",
        "created_at": _now(),
        "updated_at": _now(),
        "milestones": [],
        "current_milestone_index": 0,
        "current_task": None,
        "cycles_total": 0,
        "cycles_on_task": 0,
        "max_cycles_per_task": int(max_cycles_per_task),
        "max_total_cycles": int(max_total_cycles),
        "results": [],
        "check_runs": {},
        "manual_approvals": {},
        "blocked_reason": "",
        "waiting_for_me": [],
        "contract_version": 0,
        "last_coder_session_id": "",
        "last_check_session_id": "",
        "coder_reprompt_for_sections": False,
        # Sticky target (Cloud Code /target style)
        "target": tgt,
        "acceptance": acc,
        "project_dir": (project_dir or "").strip(),
        "target_mode": bool(tgt),
    }
    _save(state)
    changelog_path(gid).write_text(f"# CHANGELOG — {title}\n\n", encoding="utf-8")
    if tgt:
        target_md = (
            f"# TARGET — {title}\n\n"
            f"## Observable end state\n{tgt}\n\n"
            f"## Acceptance (how we know we're done)\n{acc or '(to be filled after questions)'}\n\n"
            f"## Project dir\n{project_dir or '(set after approval)'}\n"
        )
        (goals_root() / gid / "TARGET.md").write_text(target_md, encoding="utf-8")
    return state


def goal_set_target(
    goal_id: str,
    *,
    target: str = "",
    acceptance: str = "",
    project_dir: str = "",
) -> dict[str, Any]:
    """Update sticky target fields on an existing goal."""
    st = _load(goal_id)
    if target.strip():
        st["target"] = target.strip()
        st["target_mode"] = True
    if acceptance.strip():
        st["acceptance"] = acceptance.strip()
    if project_dir.strip():
        st["project_dir"] = project_dir.strip()
    st = _save(st)
    tgt = str(st.get("target") or "")
    acc = str(st.get("acceptance") or "")
    pdir = str(st.get("project_dir") or "")
    title = str(st.get("title") or goal_id)
    if tgt:
        (goals_root() / goal_id / "TARGET.md").write_text(
            f"# TARGET — {title}\n\n"
            f"## Observable end state\n{tgt}\n\n"
            f"## Acceptance (how we know we're done)\n{acc or '(pending)'}\n\n"
            f"## Project dir\n{pdir or '(pending)'}\n",
            encoding="utf-8",
        )
    return st


def target_status_text(goal_id: str = "") -> dict[str, Any]:
    """Ready Persian text: active /target progress for manager to forward."""
    st = goal_get(goal_id)
    if not isinstance(st, dict) or not st.get("id"):
        return {
            "ok": False,
            "text": "تارگیت فعالی روی disk نیست. با `/target <شرح هدف>` شروع کن.",
        }
    gid = str(st.get("id"))
    tgt = str(st.get("target") or "").strip()
    acc = str(st.get("acceptance") or "").strip()
    state = str(st.get("state") or "")
    pdir = str(st.get("project_dir") or "").strip()
    ms = st.get("milestones") or []
    done_n = sum(1 for m in ms if isinstance(m, dict) and m.get("done"))
    total_n = len(ms) if isinstance(ms, list) else 0
    cur = st.get("current_task") or {}
    brief = ""
    if isinstance(cur, dict):
        brief = str(cur.get("brief") or cur.get("title") or "").strip()
    lines = [
        "وضعیت TARGET:",
        f"- goal: {gid}",
        f"- title: {st.get('title')}",
        f"- state: {state}",
        f"- target: {tgt or '(ثبت نشده)'}",
        f"- acceptance: {acc or '(ثبت نشده)'}",
        f"- project_dir: {pdir or '(ثبت نشده)'}",
        f"- milestones: {done_n}/{total_n} done",
        f"- cycles: {st.get('cycles_total')}/{st.get('max_total_cycles')} "
        f"(task {st.get('cycles_on_task')}/{st.get('max_cycles_per_task')})",
    ]
    if brief:
        lines.append(f"- current_task: {brief[:240]}")
    waiting = st.get("waiting_for_me") or []
    if waiting:
        lines.append(f"- waiting_for_me: {', '.join(str(x) for x in waiting)}")
    if state in ("RUNNING", "VERIFYING"):
        lines.append(
            "- دستور: تا وقتی acceptance پاس نشده، بدون توقف ادامه بده "
            "(goal_next_task → task coder → checks → goal_record_result)."
        )
    elif state == "WAITING_APPROVAL":
        lines.append("- منتظر Approve قرارداد در shell هستی.")
    elif state == "DONE":
        lines.append("- TARGET تمام شده (DONE). برای کار جدید `/target` بزن.")
    return {
        "ok": True,
        "verbatim": True,
        "goal_id": gid,
        "state": state,
        "target": tgt,
        "text": "\n".join(lines),
    }


def goal_get(goal_id: str = "") -> dict[str, Any]:
    if goal_id.strip():
        st = _load(goal_id.strip())
        st["results"] = scrub_dirty_results(st.get("results") or [])
        return st
    root = goals_root()
    best = None
    best_ts = ""
    for d in root.iterdir():
        if not d.is_dir() or d.name == "briefs":
            continue
        sp = d / "state.json"
        if not sp.is_file():
            continue
        st = json.loads(sp.read_text(encoding="utf-8"))
        ts = str(st.get("updated_at") or "")
        if ts >= best_ts:
            best_ts = ts
            best = st
    if best is None:
        return {"goals": [], "active": None}
    best["results"] = scrub_dirty_results(best.get("results") or [])
    return best


def goal_list() -> list[dict[str, Any]]:
    out = []
    for d in sorted(goals_root().iterdir()):
        if not d.is_dir() or d.name == "briefs":
            continue
        sp = d / "state.json"
        if sp.is_file():
            st = json.loads(sp.read_text(encoding="utf-8"))
            out.append(
                {
                    "id": st.get("id"),
                    "title": st.get("title"),
                    "state": st.get("state"),
                    "cycles_total": st.get("cycles_total"),
                    "current_task": st.get("current_task"),
                    "waiting_for_me": st.get("waiting_for_me"),
                }
            )
    return out



def goal_delete(goal_id: str) -> dict[str, Any]:
    """Permanently remove a goal directory under agent-data/goals/<id>/."""
    import shutil

    gid = (goal_id or "").strip()
    if not gid or gid in (".", "..", "briefs"):
        raise ValueError("invalid goal_id")
    if "/" in gid or "\\" in gid or ".." in gid:
        raise ValueError("invalid goal_id")
    root = goals_root().resolve()
    d = (root / gid).resolve()
    if d.parent != root:
        raise ValueError("goal_id escapes goals root")
    if not d.is_dir() or not (d / "state.json").is_file():
        raise FileNotFoundError(f"goal not found: {gid}")
    shutil.rmtree(d)
    return {"ok": True, "deleted": gid, "path": str(d)}


def goal_set_state(
    goal_id: str,
    new_state: str,
    *,
    blocked_reason: str = "",
    waiting_for_me: list[str] | None = None,
    milestones: list[dict[str, Any]] | None = None,
    contract_version: int | None = None,
) -> dict[str, Any]:
    st = _load(goal_id)
    if new_state not in STATES:
        raise ValueError(f"invalid state {new_state}; want one of {STATES}")
    if new_state == "DONE":
        raise GoalGateError(
            "REFUSED: cannot set state=DONE directly. Use goal_record_result with "
            "mark_milestone_done after goal_run_checks + VERIFIED check_session."
        )
    st["state"] = new_state
    if blocked_reason:
        st["blocked_reason"] = blocked_reason
    if waiting_for_me is not None:
        st["waiting_for_me"] = waiting_for_me
    if milestones is not None:
        st["milestones"] = milestones
    if contract_version is not None:
        st["contract_version"] = int(contract_version)
    if new_state == "WAITING_APPROVAL":
        st["waiting_for_me"] = list(
            dict.fromkeys(
                (st.get("waiting_for_me") or [])
                + ["Approve CONTRACT.md (reply: approved)"]
            )
        )
    if new_state == "RUNNING":
        st["waiting_for_me"] = [
            x for x in (st.get("waiting_for_me") or []) if "Approve CONTRACT" not in x
        ]
        st["cycles_on_task"] = 0
    return _save(st)


def all_checks_flat(st: dict[str, Any]) -> list[dict[str, Any]]:
    by = st.get("checks_by_milestone") or {}
    out: list[dict[str, Any]] = []
    for key in sorted(by.keys(), key=lambda x: int(x) if str(x).isdigit() else 0):
        out.extend(by[key] or [])
    return out


def sync_contract_checks_section(goal_id: str, st: dict[str, Any]) -> None:
    """Rewrite validated checks section in CONTRACT.md; validate on save."""
    path = contract_path(goal_id)
    flat = all_checks_flat(st)
    block = render_checks_fence(flat)
    if path.is_file():
        text = path.read_text(encoding="utf-8")
        # Drop any prior machine checks sections / legacy fences, then append canonical block
        text = re.sub(
            r"\n## Checks \(validated.*?(?=\n## |\Z)",
            "\n",
            text,
            flags=re.IGNORECASE | re.DOTALL,
        )
        text = LEGACY_FENCE_RE.sub("", text)
        text = text.rstrip() + "\n\n" + block
    else:
        text = f"# CONTRACT — {st.get('title') or goal_id}\n\n{block}"
    errs = validate_contract_md_text(text, expected=flat)
    if errs:
        raise GoalGateError("REFUSED: CONTRACT.md validation failed:\n" + "\n".join(errs))
    path.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")


def validate_contract_on_disk(goal_id: str) -> list[str]:
    path = contract_path(goal_id)
    if not path.is_file():
        return ["CONTRACT.md missing"]
    st = _load(goal_id)
    return validate_contract_md_text(path.read_text(encoding="utf-8"), expected=all_checks_flat(st) or None)


def parse_contract_checks(goal_id: str) -> list[dict[str, Any]]:
    """Load checks from state.json (canonical). Falls back to CONTRACT only if empty."""
    st = _load(goal_id)
    flat = all_checks_flat(st)
    if flat:
        # still validate CONTRACT if present
        path = contract_path(goal_id)
        if path.is_file():
            errs = validate_contract_md_text(path.read_text(encoding="utf-8"), expected=flat)
            if errs:
                raise GoalGateError(
                    "REFUSED: CONTRACT.md invalid on load:\n" + "\n".join(errs)
                )
        return flat
    # legacy migrate from fence once
    path = contract_path(goal_id)
    if not path.is_file():
        raise GoalGateError(
            "REFUSED: no checks in state.json — call goal_set_checks first"
        )
    text = path.read_text(encoding="utf-8")
    m = CHECKS_FENCE_RE.search(text) or LEGACY_FENCE_RE.search(text)
    if not m:
        raise GoalGateError(
            "REFUSED: no checks — call agent-data_goal_set_checks (do not hand-write fences)"
        )
    payload = json.loads(m.group(1).strip())
    if isinstance(payload, dict) and "checks" in payload:
        payload = payload["checks"]
    if not isinstance(payload, list) or not payload:
        raise GoalGateError("REFUSED: checks block empty/invalid")
    # group by milestone and validate
    by: dict[str, list] = {}
    for raw in payload:
        if not isinstance(raw, dict):
            raise GoalGateError(f"REFUSED: invalid check entry: {raw!r}")
        ms = int(raw.get("milestone", 0))
        by.setdefault(str(ms), []).append(raw)
    for ms_s, items in by.items():
        validated = validate_checks_list(items, milestone=int(ms_s))
        by[ms_s] = validated
    st["checks_by_milestone"] = by
    _save(st)
    sync_contract_checks_section(goal_id, st)
    return all_checks_flat(st)


def goal_set_checks(
    goal_id: str,
    milestone: int,
    checks: list[dict[str, Any]],
) -> dict[str, Any]:
    """Canonical writer for machine checks. Rejects invalid input with field errors."""
    st = _load(goal_id)
    try:
        validated = validate_checks_list(checks, milestone=int(milestone))
    except CheckValidationError as exc:
        raise GoalGateError(str(exc)) from exc

    ms_list = st.get("milestones") or []
    ms_type = "code"
    if 0 <= int(milestone) < len(ms_list):
        ms_type = str(ms_list[int(milestone)].get("type") or "code")
        # persist type default
        ms_list[int(milestone)]["type"] = ms_type
        st["milestones"] = ms_list
    try:
        require_test_for_code_milestone(
            validated, milestone_type=ms_type, milestone_index=int(milestone)
        )
    except CheckValidationError as exc:
        raise GoalGateError(str(exc)) from exc

    by = dict(st.get("checks_by_milestone") or {})
    by[str(int(milestone))] = validated
    st["checks_by_milestone"] = by
    # clear stale run for this milestone
    runs = dict(st.get("check_runs") or {})
    runs.pop(str(int(milestone)), None)
    st["check_runs"] = runs
    _save(st)
    sync_contract_checks_section(goal_id, st)
    return {
        "goal_id": goal_id,
        "milestone": int(milestone),
        "checks": validated,
        "contract_validated": True,
    }


def approvals_log_path(goal_id: str) -> Path:
    return goal_dir(goal_id) / "approvals.jsonl"


def approvals_sim_log_path(goal_id: str) -> Path:
    return goal_dir(goal_id) / "approvals.sim.jsonl"


def _is_sim_approval_user(user: str) -> bool:
    u = (user or "").strip().lower()
    return u.startswith("prove-sim") or u.startswith("prove-") or u == "sim"


def append_approval_log(
    goal_id: str,
    *,
    check_id: str,
    approved: bool,
    user: str,
) -> None:
    """Real approvals.jsonl only accepts the OS CLI user; sims go to approvals.sim.jsonl."""
    import getpass

    who = (user or "").strip()
    row = {
        "at": _now(),
        "check_id": check_id,
        "approved": bool(approved),
        "user": who,
    }
    if _is_sim_approval_user(who):
        path = approvals_sim_log_path(goal_id)
    else:
        cli_user = getpass.getuser()
        if who != cli_user:
            raise GoalGateError(
                f"REFUSED: real approvals.jsonl only accepts CLI user {cli_user!r}, "
                f"got {who!r} (sims must use prove-sim-* → approvals.sim.jsonl)"
            )
        path = approvals_log_path(goal_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def require_interactive_tty() -> None:
    """Approve must be typed in a real terminal — pipes/redirects fail."""
    import sys

    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise GoalGateError(
            "REFUSED: agent goal approve requires an interactive TTY "
            "(stdin and stdout must be a terminal; piping/redirect fails)"
        )


def confirm_check_id_interactive(check_id: str) -> None:
    """Prompt user to type the check id back; must match exactly."""
    require_interactive_tty()
    typed = input(f"Type check id to confirm approval [{check_id}]: ").strip()
    if typed != check_id:
        raise GoalGateError(
            f"REFUSED: confirmation mismatch: typed {typed!r}, expected {check_id!r}"
        )



def goal_approve_contract(goal_id: str, *, user: str = "", via: str = "ui") -> dict[str, Any]:
    """User-facing contract approve: WAITING_APPROVAL -> RUNNING."""
    import getpass

    st = _load(goal_id)
    if st.get("state") != "WAITING_APPROVAL":
        raise GoalGateError(
            f"REFUSED: goal state is {st.get('state')!r}; contract approve only in WAITING_APPROVAL"
        )
    who = (user or "").strip() or getpass.getuser()
    append_approval_log(
        goal_id,
        check_id="CONTRACT",
        approved=True,
        user=who,
    )
    # stamp contract approval
    approvals = dict(st.get("manual_approvals") or {})
    approvals["CONTRACT"] = {
        "approved": True,
        "at": _now(),
        "via": via,
        "user": who,
    }
    st["manual_approvals"] = approvals
    _save(st)
    return goal_set_state(goal_id, "RUNNING")


def goal_approve_manual(
    goal_id: str,
    check_id: str,
    approved: bool = True,
    *,
    from_cli: bool = False,
    from_ui: bool = False,
    skip_interactive: bool = False,
    user: str = "",
    confirm_check_id: str = "",
) -> dict[str, Any]:
    """CLI or shell-UI path. Agents/MCP cannot call this successfully."""
    if not from_cli and not from_ui:
        raise PermissionError(
            "REFUSED: manual approve is CLI/UI-only. "
            "Run: python -m agent goal approve <goal_id> <check_id> "
            "or approve in the shell chat UI."
        )
    if from_ui:
        if (confirm_check_id or "").strip() != check_id:
            raise GoalGateError(
                f"REFUSED: confirmation mismatch: typed {confirm_check_id!r}, expected {check_id!r}"
            )
    elif not skip_interactive:
        confirm_check_id_interactive(check_id)
    st = _load(goal_id)
    # verify check_id exists and is manual
    flat = all_checks_flat(st) or parse_contract_checks(goal_id)
    st = _load(goal_id)
    match = next((c for c in flat if c.get("id") == check_id), None)
    if not match:
        raise GoalGateError(f"REFUSED: unknown check_id {check_id!r}")
    if match.get("type") != "manual":
        raise GoalGateError(
            f"REFUSED: check {check_id!r} type={match.get('type')}; only manual needs approve"
        )
    import getpass

    who = (user or "").strip() or getpass.getuser()
    approvals = dict(st.get("manual_approvals") or {})
    approvals[check_id] = {
        "approved": bool(approved),
        "at": _now(),
        "via": "ui" if from_ui else "cli-tty",
        "user": who,
    }
    st["manual_approvals"] = approvals
    saved = _save(st)
    append_approval_log(goal_id, check_id=check_id, approved=approved, user=who)
    return saved


def assert_milestone_has_checks(st: dict[str, Any], milestone_index: int) -> list[dict[str, Any]]:
    """Refuse start/complete when goal_set_checks has not registered checks for this milestone."""
    idx = int(milestone_index)
    by = st.get("checks_by_milestone") or {}
    checks = list(by.get(str(idx)) or [])
    if not checks:
        raise GoalGateError(
            f"REFUSED: milestone {idx} has no checks registered via goal_set_checks. "
            "Cannot start or complete this milestone."
        )
    ms_list = st.get("milestones") or []
    ms_type = "code"
    if 0 <= idx < len(ms_list):
        ms_type = str(ms_list[idx].get("type") or "code")
    try:
        require_test_for_code_milestone(
            checks, milestone_type=ms_type, milestone_index=idx
        )
    except CheckValidationError as exc:
        raise GoalGateError(str(exc)) from exc
    return checks


def goal_run_checks(goal_id: str, milestone: int) -> dict[str, Any]:
    """Execute all runnable checks for a milestone; record stdout/exit in state.json."""
    st = _load(goal_id)
    # validate CONTRACT on every run
    cerrs = validate_contract_on_disk(goal_id)
    if cerrs and all_checks_flat(st):
        raise GoalGateError("REFUSED: CONTRACT.md invalid:\n" + "\n".join(cerrs))

    checks = [
        c for c in parse_contract_checks(goal_id) if int(c["milestone"]) == int(milestone)
    ]
    if not checks:
        raise GoalGateError(
            f"REFUSED: no checks for milestone {milestone} — call goal_set_checks first"
        )

    ms_list = st.get("milestones") or []
    ms_type = "code"
    if 0 <= int(milestone) < len(ms_list):
        ms_type = str(ms_list[int(milestone)].get("type") or "code")
    try:
        require_test_for_code_milestone(
            checks, milestone_type=ms_type, milestone_index=int(milestone)
        )
    except CheckValidationError as exc:
        raise GoalGateError(str(exc)) from exc

    st = _load(goal_id)
    results: list[dict[str, Any]] = []
    all_runnable_ok = True
    for c in checks:
        if c["type"] in ("manual", "doc"):
            if c["type"] == "doc":
                # doc checks are informational; treated like manual if command empty
                appr = (st.get("manual_approvals") or {}).get(c["id"]) or {}
                # doc with no command auto-passes once listed; with command runs below
                if not (c.get("command") or "").strip():
                    results.append(
                        {
                            "id": c["id"],
                            "type": "doc",
                            "kind": c.get("kind") or "",
                            "passed": True,
                            "detail": "doc check (no command)",
                            "exit_code": None,
                            "stdout": "",
                            "stderr": "",
                        }
                    )
                    continue
            else:
                appr = (st.get("manual_approvals") or {}).get(c["id"]) or {}
                entry = {
                    "id": c["id"],
                    "type": "manual",
                    "kind": c.get("kind") or "",
                    "passed": bool(appr.get("approved")),
                    "detail": (
                        "awaiting user CLI: python -m agent goal approve "
                        f"{goal_id} {c['id']}"
                        if not appr.get("approved")
                        else "approved via CLI"
                    ),
                    "exit_code": None,
                    "stdout": "",
                    "stderr": "",
                }
                results.append(entry)
                continue
        cwd = c["cwd"] or str(agent_data_dir())
        cmd = c["command"]
        timeout = int(c.get("timeout") or c.get("timeout_s") or DEFAULT_CHECK_TIMEOUT_S)
        try:
            proc = subprocess.run(
                cmd,
                shell=True,
                cwd=cwd,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            stdout = proc.stdout or ""
            stderr = proc.stderr or ""
            exit_code = int(proc.returncode)
        except subprocess.TimeoutExpired as exc:
            stdout = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
            stderr = f"TIMEOUT after {timeout}s"
            exit_code = 124
        except OSError as exc:
            stdout = ""
            stderr = str(exc)
            exit_code = 127
        expect = int(c["expect_exit"])
        ok = exit_code == expect
        needle = c.get("expect_substring") or c.get("expect_stdout_contains") or ""
        if ok and needle and needle not in stdout:
            ok = False
            stderr = (stderr + f"\nmissing expected substring: {needle!r}").strip()
        if not ok:
            all_runnable_ok = False
        results.append(
            {
                "id": c["id"],
                "type": c["type"],
                "kind": c.get("kind") or "",
                "command": cmd,
                "cwd": cwd,
                "expect_exit": expect,
                "exit_code": exit_code,
                "stdout": stdout[-8000:],
                "stderr": stderr[-4000:],
                "passed": ok,
                "at": _now(),
            }
        )
    run_record = {
        "milestone": int(milestone),
        "at": _now(),
        "all_passed": all_runnable_ok and all(
            r["passed"] for r in results if r["type"] == "runnable"
        ),
        "manual_all_approved": all(
            r["passed"] for r in results if r["type"] == "manual"
        )
        if any(r["type"] == "manual" for r in results)
        else True,
        "results": results,
    }
    run_record["gate_ok"] = bool(run_record["all_passed"] and run_record["manual_all_approved"])
    check_runs = dict(st.get("check_runs") or {})
    check_runs[str(int(milestone))] = run_record
    st["check_runs"] = check_runs
    _save(st)
    return run_record


def _verdict_from_session(session_id: str) -> dict[str, Any]:
    """Load or run check_session; return {verdict, report}."""
    sid = (session_id or "").strip()
    if not sid:
        raise GoalGateError("REFUSED: empty evidence_session_id / check_session_id")
    # Prefer saved report under repo agent/.agent/checks
    from agent.settings import ROOT

    saved = ROOT / ".agent" / "checks" / f"{sid}.json"
    report: dict[str, Any] | None = None
    if saved.is_file():
        report = json.loads(saved.read_text(encoding="utf-8"))
    else:
        from agent.check import run_check

        report = run_check(sid)
    verdict = str((report or {}).get("verdict") or "")
    return {"verdict": verdict, "report": report, "saved": str(saved)}


def _assert_can_mark_done(
    st: dict[str, Any],
    *,
    milestone_index: int,
    check_session_id: str,
) -> dict[str, Any]:
    evid = (check_session_id or "").strip()
    if not evid:
        raise GoalGateError("REFUSED: empty evidence_session_id")

    assert_milestone_has_checks(st, milestone_index)

    run = (st.get("check_runs") or {}).get(str(int(milestone_index)))
    if not run:
        raise GoalGateError(
            f"REFUSED: no goal_run_checks record for milestone {milestone_index}. "
            "Call goal_run_checks first; runner must execute checks itself."
        )
    if not run.get("all_passed"):
        failed = [r["id"] for r in (run.get("results") or []) if not r.get("passed") and r.get("type") == "runnable"]
        raise GoalGateError(
            f"REFUSED: runnable checks not all passed for milestone {milestone_index}: {failed}"
        )
    if not run.get("manual_all_approved", True):
        pending = [
            r["id"]
            for r in (run.get("results") or [])
            if r.get("type") == "manual" and not r.get("passed")
        ]
        raise GoalGateError(
            f"REFUSED: manual checks not approved by user CLI "
            f"(python -m agent goal approve …): {pending}"
        )

    ms_list = st.get("milestones") or []
    ms_type = "code"
    if 0 <= int(milestone_index) < len(ms_list):
        ms_type = str(ms_list[int(milestone_index)].get("type") or "code")
    milestone_checks = [
        c
        for c in all_checks_flat(st)
        if int(c.get("milestone", -1)) == int(milestone_index)
    ]
    try:
        require_test_for_code_milestone(
            milestone_checks,
            milestone_type=ms_type,
            milestone_index=int(milestone_index),
        )
    except CheckValidationError as exc:
        raise GoalGateError(str(exc)) from exc
    # Ensure a kind=test runnable actually ran and passed in latest run
    if ms_type == "code":
        test_pass = [
            r
            for r in (run.get("results") or [])
            if r.get("type") == "runnable" and r.get("kind") == "test" and r.get("passed")
        ]
        if not test_pass:
            raise GoalGateError(
                f"REFUSED: code milestone {milestone_index} needs a passed kind=test "
                "runnable check in the latest goal_run_checks (pytest/node/playwright)."
            )

    vinfo = _verdict_from_session(evid)
    verdict = vinfo["verdict"]
    if verdict.startswith("REPORT MALFORMED"):
        st["coder_reprompt_for_sections"] = True
        _save(st)
        raise GoalGateError(
            "REFUSED: check_session is REPORT MALFORMED. "
            "Send coder back once to produce the three-section report "
            "(Done and verified / Done but not verified / Not done), then re-check."
        )
    if verdict.startswith("UNVERIFIED") or not verdict.startswith("VERIFIED"):
        raise GoalGateError(
            f"REFUSED: check_session verdict is {verdict!r}; need VERIFIED (weak or strong)"
        )
    return vinfo


def goal_next_task(goal_id: str, task_brief: str = "") -> dict[str, Any]:
    st = _load(goal_id)
    if st["state"] in (
        "DONE",
        "BLOCKED",
        "WAITING_APPROVAL",
        "DRAFT_CONTRACT",
        "WAITING_FEEDBACK",
        "WAITING_QUOTA",
    ):
        raise ValueError(f"cannot next_task from state {st['state']}")
    if st["cycles_total"] >= st["max_total_cycles"]:
        st["state"] = "BLOCKED"
        st["blocked_reason"] = f"max_total_cycles exhausted ({st['max_total_cycles']})"
        return _save(st)

    # Budget guard — refuse new cycle when estimated remaining capacity is too low
    from agent.budget import check_cycle_budget

    budget = check_cycle_budget()
    if not budget.get("ok"):
        st["state"] = "WAITING_QUOTA"
        st["blocked_reason"] = str(budget.get("reason") or "quota low")
        st["quota_resume_at"] = budget.get("resume_at") or ""
        st["waiting_for_me"] = [
            f"Quota low on {budget.get('route')}; resume after {st['quota_resume_at']}"
        ]
        _save(st)
        raise GoalGateError(
            f"REFUSED: WAITING_QUOTA — {budget.get('reason')} "
            f"resume_at={budget.get('resume_at')}"
        )

    ms = st.get("milestones") or []
    idx = int(st.get("current_milestone_index") or 0)
    while idx < len(ms) and ms[idx].get("done"):
        idx += 1
    st["current_milestone_index"] = idx
    if idx >= len(ms):
        # Cannot auto-DONE here without gate — require last mark_done already done
        st["state"] = "WAITING_FEEDBACK"
        st["current_task"] = None
        st["waiting_for_me"] = ["Review demo package / give feedback"]
        return _save(st)

    # Milestone cannot start without registered checks
    assert_milestone_has_checks(st, idx)

    milestone = ms[idx]
    brief = task_brief.strip() or (
        f"Milestone {idx + 1}: {milestone.get('title')}\n"
        f"Checks: {milestone.get('checks')}\n"
        f"Do not: expand scope beyond CONTRACT.md."
    )
    st["current_task"] = {
        "milestone_index": idx,
        "title": milestone.get("title"),
        "brief": brief,
        "attempts": int(st.get("cycles_on_task") or 0),
    }
    st["state"] = "RUNNING"
    st["quota_resume_at"] = ""
    return _save(st)


def goal_record_result(
    goal_id: str,
    *,
    passed: bool,
    evidence: str = "",
    coder_session_id: str = "",
    check_session_id: str = "",
    mark_milestone_done: bool = False,
) -> dict[str, Any]:
    st = _load(goal_id)
    st["cycles_total"] = int(st.get("cycles_total") or 0) + 1
    st["cycles_on_task"] = int(st.get("cycles_on_task") or 0) + 1
    if coder_session_id:
        st["last_coder_session_id"] = coder_session_id
    if check_session_id:
        st["last_check_session_id"] = check_session_id

    evid = (check_session_id or "").strip()
    # Hard refuse dirty passed=True with empty evidence
    if passed and not evid:
        entry = {
            "at": _now(),
            "passed": False,
            "evidence": evidence,
            "coder_session_id": coder_session_id,
            "check_session_id": "",
            "milestone_index": (st.get("current_task") or {}).get("milestone_index"),
            "cycles_on_task": st["cycles_on_task"],
            "refused": True,
            "refuse_reason": "passed=True with empty evidence_session_id",
        }
        st.setdefault("results", []).append(entry)
        st["state"] = "VERIFYING"
        _save(st)
        raise GoalGateError("REFUSED: passed=True with empty evidence_session_id")

    entry = {
        "at": _now(),
        "passed": bool(passed),
        "evidence": evidence,
        "coder_session_id": coder_session_id,
        "check_session_id": evid,
        "milestone_index": (st.get("current_task") or {}).get("milestone_index"),
        "cycles_on_task": st["cycles_on_task"],
    }

    if passed and mark_milestone_done:
        idx = int((st.get("current_task") or {}).get("milestone_index") or st.get("current_milestone_index") or 0)
        try:
            vinfo = _assert_can_mark_done(st, milestone_index=idx, check_session_id=evid)
            entry["verdict"] = vinfo["verdict"]
            entry["checks_run"] = (st.get("check_runs") or {}).get(str(idx))
        except GoalGateError as exc:
            entry["passed"] = False
            entry["refused"] = True
            entry["refuse_reason"] = str(exc)
            st.setdefault("results", []).append(entry)
            st["state"] = "VERIFYING"
            _save(st)
            raise

        ms = st.get("milestones") or []
        if 0 <= idx < len(ms):
            ms[idx]["done"] = True
            ms[idx]["evidence_session_id"] = evid
        st["milestones"] = ms
        st["current_milestone_index"] = idx + 1
        st["cycles_on_task"] = 0
        st["current_task"] = None
        st["coder_reprompt_for_sections"] = False
        if st["current_milestone_index"] >= len(ms):
            st["state"] = "DONE"
            st["waiting_for_me"] = ["Review demo package / give feedback"]
            try:
                assert_done_invariants(st)
            except GoalGateError as exc:
                entry["passed"] = False
                entry["refused"] = True
                entry["refuse_reason"] = str(exc)
                st["state"] = "WAITING_FEEDBACK"
                st["waiting_for_me"] = [
                    "Cannot mark DONE — unfinished milestones or failed/pending checks"
                ]
                st.setdefault("results", []).append(entry)
                _save(st)
                raise
        else:
            st["state"] = "RUNNING"
    elif not passed:
        if st["cycles_on_task"] >= st["max_cycles_per_task"]:
            st["state"] = "BLOCKED"
            st["blocked_reason"] = (
                f"Task failed after {st['cycles_on_task']} attempts "
                f"(limit {st['max_cycles_per_task']}). {evidence}"
            )
            st["waiting_for_me"] = ["Decide: change contract, raise budget, or abort"]
        else:
            st["state"] = "RUNNING"
    else:
        # passed but not marking done
        st["state"] = "VERIFYING"

    st.setdefault("results", []).append(entry)
    if st["cycles_total"] >= st["max_total_cycles"] and st["state"] not in ("DONE",):
        st["state"] = "BLOCKED"
        st["blocked_reason"] = (
            st.get("blocked_reason")
            or f"max_total_cycles exhausted ({st['max_total_cycles']})"
        )
    return _save(st)


def goal_stop(goal_id: str, reason: str, new_state: str = "BLOCKED") -> dict[str, Any]:
    st = _load(goal_id)
    if new_state not in ("BLOCKED", "WAITING_FEEDBACK", "WAITING_APPROVAL", "WAITING_QUOTA"):
        if new_state == "DONE":
            raise GoalGateError(
                "REFUSED: cannot goal_stop to DONE; complete milestones via gated goal_record_result"
            )
        raise ValueError(
            "stop new_state must be BLOCKED|WAITING_FEEDBACK|WAITING_APPROVAL|WAITING_QUOTA"
        )
    st["state"] = new_state
    st["blocked_reason"] = reason if new_state == "BLOCKED" else st.get("blocked_reason") or ""
    if new_state == "WAITING_FEEDBACK":
        st["waiting_for_me"] = list(
            dict.fromkeys((st.get("waiting_for_me") or []) + ["Provide feedback on demo"])
        )
    return _save(st)


def append_changelog(goal_id: str, version: int, summary: str) -> None:
    path = changelog_path(goal_id)
    if not path.is_file():
        path.write_text("# CHANGELOG\n\n", encoding="utf-8")
    with path.open("a", encoding="utf-8") as fh:
        fh.write(f"\n## v{version} — {_now()}\n\n{summary.strip()}\n")


def scrub_goal_results(goal_id: str) -> dict[str, Any]:
    """Persist scrub of dirty passed=True empty-evidence entries."""
    st = _load(goal_id)
    before = len(st.get("results") or [])
    st["results"] = scrub_dirty_results(st.get("results") or [])
    scrubbed_n = sum(1 for r in st["results"] if r.get("scrubbed"))
    _save(st)
    return {"goal_id": goal_id, "results": before, "scrubbed_flagged": scrubbed_n}
