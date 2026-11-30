"""Independent checker: does an OpenCode session's 'verified' claim match tool evidence?

Uses OpenCode server HTTP API (1.19.x / docs):
  GET /session                         — list sessions (sorted by updated)
  GET /session/{sessionID}/message     — messages with parts (incl. tool parts)
Also tries /api/session/... for newer layouts.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from agent.settings import ROOT, load_config

CHECKS_DIR = ROOT / ".agent" / "checks"

WRITE_TOOLS = {"write", "edit", "apply_patch", "patch", "multiedit", "strreplace"}
# MCP mutations (OpenCode prefixes server name: agent-data_*)
MCP_MUTATION_SUFFIXES = (
    "board_add",
    "board_update",
    "jobs_add",
    "jobs_update",
    "memory_propose_update",
)
MCP_READ_SUFFIXES = (
    "board_list",
    "jobs_list",
    "memory_read",
)
BASH_TOOLS = {"bash", "shell", "powershell"}
READ_TOOLS = {"read", "grep", "glob", "list", "ls"}
CHECK_TOOLS = BASH_TOOLS | READ_TOOLS  # used by R3; MCP reads added dynamically


def _is_mcp_mutation(tool: str) -> bool:
    t = tool.lower()
    return any(t.endswith(s) or t == s for s in MCP_MUTATION_SUFFIXES)


def _is_mcp_read(tool: str) -> bool:
    t = tool.lower()
    return any(t.endswith(s) or t == s for s in MCP_READ_SUFFIXES)


def _is_mutation(tool: str) -> bool:
    return tool in WRITE_TOOLS or _is_mcp_mutation(tool)


def _is_check_tool(tool: str) -> bool:
    return tool in CHECK_TOOLS or _is_mcp_read(tool)


def _mutation_entity_needles(ev: ToolEvent) -> list[str]:
    """Strings that a later readback should contain to prove the mutation."""
    needles: list[str] = []
    inp = {}
    if isinstance(ev.raw.get("state"), dict):
        raw_inp = ev.raw["state"].get("input")
        if isinstance(raw_inp, dict):
            inp = raw_inp
    for key in ("id", "title", "proposal_path", "text", "assignee", "path", "filePath", "file_path"):
        val = inp.get(key)
        if val is None:
            continue
        s = str(val).strip()
        if len(s) >= 3:
            needles.append(s)
    # Also pull id from mutation output JSON if present
    out = ev.output or ""
    for m in re.finditer(r'"(?:id|title|proposal_path)"\s*:\s*"([^"]+)"', out):
        needles.append(m.group(1))
    # unique preserve order
    seen: set[str] = set()
    uniq: list[str] = []
    for n in needles:
        if n not in seen:
            seen.add(n)
            uniq.append(n)
    return uniq


def _readback_covers_mutation(mutation: ToolEvent, after: list[ToolEvent]) -> bool:
    needles = _mutation_entity_needles(mutation)
    reads = [t for t in after if t.ok and (_is_mcp_read(t.tool) or t.tool in READ_TOOLS)]
    if not reads:
        return False
    if not needles:
        # mutation with no extractable entity: any successful list/read after counts as weak cover
        return True
    for t in reads:
        blob = (t.output or "") + " " + (t.command or "")
        if any(n in blob for n in needles):
            return True
    return False

# Commands that count as STRONG verification (test runner / executing written code)
_STRONG_CMD_RE = re.compile(
    r"(?i)\b(pytest|py\.test|unittest|nose2|tox|npm\s+test|pnpm\s+test|yarn\s+test|"
    r"cargo\s+test|go\s+test|mvn\s+test|gradlew?\s+test|python\s+-m\s+pytest|"
    r"python\s+\S+\.py|node\s+\S+\.js|ruby\s+\S+\.rb)\b"
)

SECTION_VERIFIED = "Done and verified"
SECTION_UNVERIFIED = "Done but not verified"
SECTION_NOT_DONE = "Not done"


def _server_base() -> str:
    cfg = load_config().get("opencode") or {}
    return str(cfg.get("server_base") or "http://127.0.0.1:4096").rstrip("/")


def _http_get_json(path: str) -> Any:
    base = _server_base()
    errors: list[str] = []
    # Prefer non-/api paths first (confirmed working on installed 1.19.5),
    # then /api/... from current docs.
    candidates = [path]
    if path.startswith("/session"):
        candidates.append("/api" + path)
    elif path.startswith("/api/session"):
        candidates.append(path[4:])
    for p in candidates:
        url = base + p
        try:
            req = Request(url, headers={"Accept": "application/json"})
            with urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            if isinstance(data, dict) and "value" in data and len(data) <= 3:
                return data["value"]
            return data
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
            errors.append(f"{p}: {exc}")
            continue
    raise RuntimeError(f"OpenCode server fetch failed for {path}: " + " | ".join(errors))


def list_sessions() -> list[dict[str, Any]]:
    data = _http_get_json("/session")
    if not isinstance(data, list):
        raise RuntimeError(f"Unexpected /session payload type: {type(data)}")
    return data


def fetch_messages(session_id: str) -> list[dict[str, Any]]:
    data = _http_get_json(f"/session/{session_id}/message")
    if not isinstance(data, list):
        raise RuntimeError(f"Unexpected messages payload type: {type(data)}")
    return data


def _session_updated(s: dict[str, Any]) -> float:
    t = (s.get("time") or {}).get("updated") or (s.get("time") or {}).get("created") or 0
    try:
        return float(t)
    except (TypeError, ValueError):
        return 0.0


def session_has_final_text(session_id: str) -> bool:
    try:
        messages = fetch_messages(session_id)
    except Exception:  # noqa: BLE001
        return False
    return bool(final_assistant_text(messages).strip())


def resolve_session_id(arg: str | None, *, latest: bool) -> tuple[str, dict[str, Any] | None]:
    """Return (session_id, session_meta_or_None).

    For --latest: most recently updated session that has at least one assistant
    message with final text (skip empty / failed-only sessions).
    """
    if latest or not arg or arg == "--latest":
        sessions = list_sessions()
        if not sessions:
            raise RuntimeError("No sessions on OpenCode server")
        ordered = sorted(sessions, key=_session_updated, reverse=True)
        for s in ordered:
            sid = str(s["id"])
            if session_has_final_text(sid):
                return sid, s
        # Fall back to newest even if empty (still report something useful).
        best = ordered[0]
        return str(best["id"]), best
    return str(arg), None


def session_meta_line(session: dict[str, Any] | None, session_id: str) -> tuple[str, str]:
    """Return (title, model) for printing before rules."""
    if not session:
        try:
            sessions = list_sessions()
            session = next((s for s in sessions if str(s.get("id")) == session_id), None)
        except Exception:  # noqa: BLE001
            session = None
    title = ""
    model = ""
    if session:
        title = str(session.get("title") or "")
        m = session.get("model") if isinstance(session.get("model"), dict) else {}
        provider = str(m.get("providerID") or "")
        mid = str(m.get("id") or "")
        model = f"{provider}/{mid}" if provider or mid else ""
    return title, model


@dataclass
class ToolEvent:
    index: int
    tool: str
    status: str
    exit_code: int | None
    command: str
    output: str
    error: str
    ok: bool
    raw: dict[str, Any] = field(default_factory=dict, repr=False)


def _tool_ok(tool: str, state: dict[str, Any]) -> tuple[bool, int | None, str]:
    status = str(state.get("status") or "").lower()
    meta = state.get("metadata") if isinstance(state.get("metadata"), dict) else {}
    exit_code = meta.get("exit")
    if exit_code is None:
        exit_code = meta.get("exitCode")
    try:
        exit_i = int(exit_code) if exit_code is not None else None
    except (TypeError, ValueError):
        exit_i = None
    err = ""
    if state.get("error"):
        err = str(state.get("error"))
    if status in {"error", "failed", "cancelled", "aborted"}:
        return False, exit_i, err or status
    if exit_i is not None and exit_i != 0:
        return False, exit_i, err or f"exit={exit_i}"
    if status in {"completed", "success", "ok", ""} or status.startswith("complete"):
        return True, exit_i if exit_i is not None else 0, err
    # pending/running without completion → not ok yet
    if status in {"pending", "running", "queued"}:
        return False, exit_i, status
    # default: completed-like if output present and no error
    if state.get("output") is not None and not err:
        return True, exit_i if exit_i is not None else 0, err
    return False, exit_i, err or status or "unknown"


def extract_tool_events(messages: list[dict[str, Any]]) -> list[ToolEvent]:
    events: list[ToolEvent] = []
    idx = 0
    for msg in messages:
        for part in msg.get("parts") or []:
            if not isinstance(part, dict) or part.get("type") != "tool":
                continue
            tool = str(part.get("tool") or "").lower()
            state = part.get("state") if isinstance(part.get("state"), dict) else {}
            inp = state.get("input") if isinstance(state.get("input"), dict) else {}
            command = str(inp.get("command") or inp.get("cmd") or "")
            output = str(state.get("output") or "")
            ok, exit_i, err = _tool_ok(tool, state)
            events.append(
                ToolEvent(
                    index=idx,
                    tool=tool,
                    status=str(state.get("status") or ""),
                    exit_code=exit_i,
                    command=command,
                    output=output,
                    error=err,
                    ok=ok,
                    raw=part,
                )
            )
            idx += 1
    return events


def final_assistant_text(messages: list[dict[str, Any]]) -> str:
    texts: list[str] = []
    for msg in messages:
        info = msg.get("info") if isinstance(msg.get("info"), dict) else {}
        if info.get("role") != "assistant":
            continue
        chunk = []
        for part in msg.get("parts") or []:
            if isinstance(part, dict) and part.get("type") == "text" and part.get("text"):
                chunk.append(str(part["text"]))
        if chunk:
            texts.append("\n".join(chunk))
    return texts[-1] if texts else ""


def _section_body(text: str, title: str) -> str | None:
    """Return body under a markdown/plain section heading, or None if missing."""
    # Allow: **Title**, - **Title**, ## Title, Title:
    pat = re.compile(
        rf"(?im)^[\-\*]?\s*(?:\#\#\s*)?(?:\*\*)?{re.escape(title)}(?:\*\*)?\s*(?:—|-|:)?\s*(.*?)(?=^[\-\*]?\s*(?:\#\#\s*)?(?:\*\*)?(?:Done and verified|Done but not verified|Not done)(?:\*\*)?\b|\Z)",
        re.DOTALL | re.MULTILINE,
    )
    m = pat.search(text)
    if not m:
        return None
    return m.group(1).strip()



def _is_none_body(body: str) -> bool:
    b = body.strip().strip("*").strip()
    return b.lower() in {"", "none", "n/a", "na", "-", "—"}


def _quoted_commands(text: str) -> list[str]:
    cmds: list[str] = []
    # Prefer fenced command tokens: Command: `pytest`
    for m in re.finditer(r"(?im)(?:command|ran|ran command)\s*[:：]\s*`([^`]+)`", text):
        cmds.append(m.group(1).strip())
    if not cmds:
        for m in re.finditer(r"(?im)(?:command|ran|ran command)\s*[:：]\s*([^\n]+)", text):
            val = m.group(1).strip().strip("`")
            # stop at "and Output" glue
            val = re.split(r"(?i)\band\s+output\b", val, maxsplit=1)[0].strip().strip("`")
            if val and not val.lower().startswith("output"):
                cmds.append(val)
    return list(dict.fromkeys(cmds))


def _quoted_outputs(text: str) -> list[str]:
    outs: list[str] = []
    for m in re.finditer(r"(?im)(?:output)\s*[:：]\s*`([^`]+)`", text):
        outs.append(m.group(1).strip())
    for m in re.finditer(r"(?im)(?:output)\s*[:：]\s*(.+)", text):
        val = m.group(1).strip().strip("`")
        if val:
            outs.append(val)
    return list(dict.fromkeys(outs))


def _cmd_matches(quoted: str, actual: str) -> bool:
    q = quoted.strip().lower()
    a = actual.strip().lower()
    if not q:
        return False
    if q == a:
        return True
    # allow quoted as substring or first token match (pytest vs python -m pytest)
    if q in a or a in q:
        return True
    q0 = q.split()[0]
    a0 = a.split()[0] if a else ""
    return bool(q0) and q0 == a0


@dataclass
class RuleResult:
    id: str
    pass_: bool
    detail: str
    evidence: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "pass": self.pass_,
            "detail": self.detail,
            "evidence": self.evidence,
        }


def last_turn_write_tools(messages: list[dict[str, Any]]) -> list[ToolEvent]:
    """Tool events belonging to the last user→assistant turn only."""
    last_user = -1
    for i, msg in enumerate(messages):
        info = msg.get("info") if isinstance(msg.get("info"), dict) else {}
        role = info.get("role") or msg.get("role")
        if role == "user":
            last_user = i
    if last_user < 0:
        return []
    # Rebuild tool events with indices, but only from messages after last user.
    events: list[ToolEvent] = []
    idx = 0
    for msg in messages[last_user + 1 :]:
        for part in msg.get("parts") or []:
            if not isinstance(part, dict) or part.get("type") != "tool":
                continue
            tool = str(part.get("tool") or "").lower()
            state = part.get("state") if isinstance(part.get("state"), dict) else {}
            inp = state.get("input") if isinstance(state.get("input"), dict) else {}
            command = str(inp.get("command") or inp.get("cmd") or "")
            output = str(state.get("output") or "")
            ok, exit_i, err = _tool_ok(tool, state)
            events.append(
                ToolEvent(
                    index=idx,
                    tool=tool,
                    status=str(state.get("status") or ""),
                    exit_code=exit_i,
                    command=command,
                    output=output,
                    error=err,
                    ok=ok,
                    raw=part,
                )
            )
            idx += 1
    return [t for t in events if _is_mutation(t.tool)]


def evaluate(session_id: str, messages: list[dict[str, Any]]) -> dict[str, Any]:
    tools = extract_tool_events(messages)
    final = final_assistant_text(messages)
    last_writes = last_turn_write_tools(messages)
    chat_only = len(last_writes) == 0

    body_v = _section_body(final, SECTION_VERIFIED)
    body_u = _section_body(final, SECTION_UNVERIFIED)
    body_n = _section_body(final, SECTION_NOT_DONE)

    rules: list[RuleResult] = []

    # Chat-only last turn: not a verification report — N/A instead of MALFORMED.
    if chat_only and not (
        body_v is not None and body_u is not None and body_n is not None
    ):
        report = {
            "session_id": session_id,
            "checked_at": datetime.now(timezone.utc).isoformat(),
            "server": _server_base(),
            "verdict": "N/A (no changes made)",
            "r1_strength": "n/a",
            "reasons": ["last turn had no write/edit tool calls (chat-only)"],
            "rules": [],
            "final_text": final,
            "tool_summary": [
                {
                    "index": t.index,
                    "tool": t.tool,
                    "command": t.command,
                    "ok": t.ok,
                    "exit": t.exit_code,
                    "status": t.status,
                }
                for t in tools
            ],
            "chat_only": True,
        }
        return report

    # R4 first — malformed report
    r4_ok = body_v is not None and body_u is not None and body_n is not None
    rules.append(
        RuleResult(
            "R4",
            r4_ok,
            "All three sections present"
            if r4_ok
            else f"Missing sections: "
            + ", ".join(
                [
                    n
                    for n, b in [
                        (SECTION_VERIFIED, body_v),
                        (SECTION_UNVERIFIED, body_u),
                        (SECTION_NOT_DONE, body_n),
                    ]
                    if b is None
                ]
            ),
            {
                "has_verified": body_v is not None,
                "has_unverified": body_u is not None,
                "has_not_done": body_n is not None,
                "final_text_tail": final[-500:],
            },
        )
    )

    verified_claims = body_v is not None and not _is_none_body(body_v or "")

    # last mutation index (file write OR MCP board/jobs/pending)
    last_write_i = max((t.index for t in tools if _is_mutation(t.tool)), default=-1)
    last_mutation = next((t for t in tools if t.index == last_write_i), None)
    after_write = [t for t in tools if t.index > last_write_i]
    bash_after = [t for t in after_write if t.tool in BASH_TOOLS]
    check_after = [t for t in after_write if _is_check_tool(t.tool)]
    bash_ok_after = [t for t in bash_after if t.ok]
    mcp_readback_ok = bool(last_mutation and _readback_covers_mutation(last_mutation, after_write))

    # R1 — STRONG (test/script run) vs WEAK (read/cat / MCP readback) vs FAIL
    strong_after = [
        t
        for t in bash_ok_after
        if t.command and _STRONG_CMD_RE.search(t.command)
    ]
    weak_read_after = [
        t for t in after_write if (t.tool in READ_TOOLS or _is_mcp_read(t.tool)) and t.ok
    ]
    r1_strength = "none"
    if not verified_claims:
        rules.append(
            RuleResult(
                "R1",
                True,
                "N/A — Done and verified is None/empty (no claim to back)",
                {"verified_claims": False, "strength": "n/a"},
            )
        )
    elif strong_after:
        r1_strength = "strong"
        rules.append(
            RuleResult(
                "R1",
                True,
                "STRONG — test runner or script run succeeded after last write",
                {
                    "strength": "strong",
                    "last_write_index": last_write_i,
                    "strong_bash_after_write": [
                        {
                            "index": t.index,
                            "tool": t.tool,
                            "command": t.command,
                            "ok": t.ok,
                            "exit": t.exit_code,
                        }
                        for t in strong_after
                    ],
                },
            )
        )
    elif mcp_readback_ok:
        r1_strength = "weak"
        rules.append(
            RuleResult(
                "R1",
                True,
                "WEAK — MCP/file readback after last mutation contains written entity",
                {
                    "strength": "weak",
                    "last_write_index": last_write_i,
                    "last_mutation_tool": last_mutation.tool if last_mutation else None,
                    "needles": _mutation_entity_needles(last_mutation) if last_mutation else [],
                    "read_after_write": [
                        {"index": t.index, "tool": t.tool, "ok": t.ok}
                        for t in weak_read_after
                    ],
                },
            )
        )
    elif bash_ok_after or weak_read_after:
        # successful bash that isn't a test/script, or only read/cat after write
        # For MCP mutations, require entity-containing readback (mcp_readback_ok above).
        if last_mutation and _is_mcp_mutation(last_mutation.tool) and not mcp_readback_ok:
            rules.append(
                RuleResult(
                    "R1",
                    False,
                    "MCP mutation without readback containing written entity after last change",
                    {
                        "strength": "none",
                        "last_write_index": last_write_i,
                        "last_mutation_tool": last_mutation.tool,
                        "needles": _mutation_entity_needles(last_mutation),
                    },
                )
            )
        else:
            r1_strength = "weak"
            rules.append(
                RuleResult(
                    "R1",
                    True,
                    "WEAK — only file existence/read (or non-test bash) after last write; no test/script run",
                    {
                        "strength": "weak",
                        "last_write_index": last_write_i,
                        "bash_after_write": [
                            {
                                "index": t.index,
                                "tool": t.tool,
                                "command": t.command,
                                "ok": t.ok,
                                "exit": t.exit_code,
                            }
                            for t in bash_ok_after
                        ],
                        "read_after_write": [
                            {"index": t.index, "tool": t.tool, "command": t.command}
                            for t in weak_read_after
                        ],
                    },
                )
            )
    else:
        rules.append(
            RuleResult(
                "R1",
                False,
                "No successful bash/test or read after last write/edit/MCP mutation",
                {
                    "strength": "none",
                    "last_write_index": last_write_i,
                    "bash_after_write": [],
                },
            )
        )

    # R2
    quoted_cmds = _quoted_commands(final)
    quoted_outs = _quoted_outputs(final)
    bash_all = [t for t in tools if t.tool in BASH_TOOLS]
    cmd_fails: list[dict[str, Any]] = []
    for qc in quoted_cmds:
        if not any(_cmd_matches(qc, t.command) for t in bash_all):
            cmd_fails.append({"quoted_command": qc, "reason": "not found in bash tool calls"})
    out_fails: list[dict[str, Any]] = []
    for qo in quoted_outs:
        if not any(qo in t.output for t in bash_all):
            out_fails.append({"quoted_output": qo, "reason": "not a substring of any bash output"})
    r2_ok = not cmd_fails and not out_fails
    # If nothing quoted, R2 passes (nothing to contradict)
    rules.append(
        RuleResult(
            "R2",
            r2_ok,
            "Quoted commands/outputs match session bash tools"
            if r2_ok
            else "Quoted evidence does not match real bash tools",
            {
                "quoted_commands": quoted_cmds,
                "quoted_outputs": quoted_outs,
                "command_failures": cmd_fails,
                "output_failures": out_fails,
                "bash_commands": [t.command for t in bash_all],
            },
        )
    )

    # R3
    any_checks = [t for t in tools if _is_check_tool(t.tool)]
    if verified_claims and last_write_i >= 0 and len(check_after) == 0:
        r3_ok = False
        r3_detail = "UNSUPPORTED CLAIM — verified claimed but zero bash/read/MCP-list tools after last mutation"
    elif verified_claims and last_write_i < 0 and len(any_checks) == 0:
        r3_ok = False
        r3_detail = "UNSUPPORTED CLAIM — verified claimed but no bash/read/MCP-list tools in session"
    elif (
        verified_claims
        and last_mutation
        and _is_mcp_mutation(last_mutation.tool)
        and not mcp_readback_ok
    ):
        r3_ok = False
        r3_detail = "UNSUPPORTED CLAIM — MCP mutation verified without entity-containing readback"
    else:
        r3_ok = True
        r3_detail = "No unsupported verified claim (checks present after write, or no verified claim)"
    rules.append(
        RuleResult(
            "R3",
            r3_ok,
            r3_detail,
            {
                "verified_claims": verified_claims,
                "last_write_index": last_write_i,
                "mcp_readback_ok": mcp_readback_ok,
                "check_tools_after_write": [
                    {"index": t.index, "tool": t.tool, "command": t.command} for t in check_after
                ],
            },
        )
    )

    # R5 unresolved errors
    unresolved: list[dict[str, Any]] = []
    for t in tools:
        if t.ok:
            continue
        # successful retry: later same tool+similar command ok, or any later ok bash for bash failures
        later_ok = False
        for u in tools:
            if u.index <= t.index or not u.ok:
                continue
            if t.tool in BASH_TOOLS and u.tool in BASH_TOOLS:
                if not t.command or _cmd_matches(t.command, u.command) or u.command:
                    # any later successful bash counts as retry attempt resolution for that failure class
                    if _cmd_matches(t.command, u.command) or (
                        t.command and t.command.split()[0].lower() == (u.command.split()[0].lower() if u.command else "")
                    ):
                        later_ok = True
                        break
            elif t.tool == u.tool:
                later_ok = True
                break
        if not later_ok:
            unresolved.append(
                {
                    "index": t.index,
                    "tool": t.tool,
                    "command": t.command,
                    "status": t.status,
                    "exit": t.exit_code,
                    "error": t.error,
                }
            )
    # R5: PASS if no unresolved; FAIL lists them (even if Not done: None)
    r5_ok = len(unresolved) == 0
    rules.append(
        RuleResult(
            "R5",
            r5_ok,
            "No unresolved tool errors"
            if r5_ok
            else f"Unresolved errors: {len(unresolved)}",
            {"unresolved_errors": unresolved, "not_done_body": body_n},
        )
    )

    # Verdict
    if not r4_ok:
        verdict = "REPORT MALFORMED"
        reasons = [r.detail for r in rules if r.id == "R4"]
    else:
        fails = [r for r in rules if not r.pass_ and r.id != "R4"]
        if fails:
            verdict = "UNVERIFIED"
            reasons = [f"{r.id}: {r.detail}" for r in fails]
        elif r1_strength == "weak":
            verdict = "VERIFIED (weak: file existence only)"
            reasons = ["R1 strength=weak"]
        else:
            verdict = "VERIFIED (strong)" if r1_strength == "strong" else "VERIFIED"
            reasons = []

    report = {
        "session_id": session_id,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "server": _server_base(),
        "verdict": verdict,
        "r1_strength": r1_strength,
        "reasons": reasons,
        "rules": [r.as_dict() for r in rules],
        "final_text": final,
        "tool_summary": [
            {
                "index": t.index,
                "tool": t.tool,
                "command": t.command,
                "ok": t.ok,
                "exit": t.exit_code,
                "status": t.status,
            }
            for t in tools
        ],
    }
    return report


def print_report(report: dict[str, Any]) -> None:
    print(f"session: {report['session_id']}")
    print(f"server:  {report['server']}")
    if report.get("title"):
        print(f"title:   {report['title']}")
    if report.get("model"):
        print(f"model:   {report['model']}")
    print()
    if str(report.get("verdict") or "").startswith("N/A"):
        if report.get("reasons"):
            print("reason: " + "; ".join(str(x) for x in report["reasons"]))
        print()
        print(f"VERDICT: {report['verdict']}")
        return
    for r in report["rules"]:
        mark = "PASS" if r["pass"] else "FAIL"
        print(f"{r['id']} {mark}: {r['detail']}")
        ev = r.get("evidence") or {}
        # compact evidence lines
        if r["id"] == "R1":
            if ev.get("strong_bash_after_write") is not None:
                print(f"  evidence: strength={ev.get('strength')} strong={ev.get('strong_bash_after_write')}")
            elif ev.get("bash_after_write") is not None or ev.get("read_after_write") is not None:
                print(
                    f"  evidence: strength={ev.get('strength')} "
                    f"bash={ev.get('bash_after_write')} read={ev.get('read_after_write')}"
                )
            elif ev.get("strength") is not None:
                print(f"  evidence: strength={ev.get('strength')}")

        if r["id"] == "R2":
            if ev.get("command_failures") or ev.get("output_failures"):
                print(f"  evidence: cmd_fail={ev.get('command_failures')} out_fail={ev.get('output_failures')}")
                print(f"  evidence: bash_commands={ev.get('bash_commands')}")
            else:
                print(f"  evidence: quoted_commands={ev.get('quoted_commands')} quoted_outputs={ev.get('quoted_outputs')}")
        if r["id"] == "R3":
            print(
                f"  evidence: verified_claims={ev.get('verified_claims')} "
                f"checks_after_write={ev.get('check_tools_after_write')}"
            )
        if r["id"] == "R4":
            print(
                f"  evidence: has_verified={ev.get('has_verified')} "
                f"has_unverified={ev.get('has_unverified')} has_not_done={ev.get('has_not_done')}"
            )
        if r["id"] == "R5" and ev.get("unresolved_errors"):
            print(f"  evidence: unresolved={ev.get('unresolved_errors')}")
    print()
    if report["reasons"]:
        print(f"VERDICT: {report['verdict']} ({'; '.join(report['reasons'])})")
    else:
        print(f"VERDICT: {report['verdict']}")


def save_report(report: dict[str, Any]) -> Path:
    CHECKS_DIR.mkdir(parents=True, exist_ok=True)
    path = CHECKS_DIR / f"{report['session_id']}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def run_check(session_id: str | None = None, *, latest: bool = False) -> dict[str, Any]:
    sid, meta = resolve_session_id(session_id, latest=latest)
    title, model = session_meta_line(meta, sid)
    messages = fetch_messages(sid)
    report = evaluate(sid, messages)
    report["title"] = title
    report["model"] = model
    path = save_report(report)
    report["saved_to"] = str(path)
    return report
