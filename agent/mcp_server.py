"""Local MCP stdio server for agent-data tools (OpenCode 1.19.5 local MCP).

Uses Content-Length framed JSON-RPC 2.0 on stdin/stdout (MCP stdio transport).
"""

from __future__ import annotations

import json
import sys
import traceback
from typing import Any

from agent import mcp_store
from agent.data_paths import agent_data_dir, ensure_data_layout

SERVER_NAME = "agent-data"
SERVER_VERSION = "0.1.0"

TOOLS: list[dict[str, Any]] = [
    {
        "name": "memory_read",
        "description": "Read the confirmed freelancer profile (profile.md).",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "memory_propose_update",
        "description": (
            "Propose a profile update. Appends ONLY to profile.pending.md; "
            "never modifies profile.md. User applies with: python -m agent profile apply"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Markdown proposal text"},
            },
            "required": ["text"],
            "additionalProperties": False,
        },
    },
    {
        "name": "board_add",
        "description": "Add a task to the shared board (board.json).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "assignee": {
                    "type": "string",
                    "description": "Agent name: freelancer|manager|marketer|coder|build",
                },
                "acceptance": {"type": "string"},
                "priority": {"type": "string", "description": "low|medium|high"},
                "status": {"type": "string", "description": "todo|doing|done|blocked"},
                "notes": {"type": "string"},
            },
            "required": ["title"],
            "additionalProperties": False,
        },
    },
    {
        "name": "board_update",
        "description": (
            "Update fields on an existing board task by id. "
            "status=done REQUIRES evidence_session_id whose check_session report "
            "verdict is VERIFIED (strong) or VERIFIED (weak); otherwise rejected."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string"},
                "title": {"type": "string"},
                "assignee": {"type": "string"},
                "acceptance": {"type": "string"},
                "priority": {"type": "string"},
                "status": {"type": "string"},
                "notes": {"type": "string"},
                "evidence_session_id": {
                    "type": "string",
                    "description": "Required when status=done; session id previously passed to check_session",
                },
            },
            "required": ["id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "check_session",
        "description": (
            "Run agent check on an OpenCode session_id. Writes .agent/checks/<id>.json "
            "and returns the same verdict/rules as `python -m agent check`."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string"},
            },
            "required": ["session_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "lint_file",
        "description": (
            "Lint a proposal/gig markdown file (same as `python -m agent proposal-lint`). "
            "kind=proposal|gig."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "kind": {"type": "string", "description": "proposal|gig (default proposal)"},
                "job": {"type": "string", "description": "Optional job text for L4"},
            },
            "required": ["path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "board_list",
        "description": "List all board tasks.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "jobs_add",
        "description": "Log a job/proposal entry into jobs.json.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "status": {
                    "type": "string",
                    "description": "suggested|drafted|skipped|applied|replied|won|lost",
                },
                "fit_score": {"type": "number"},
                "recommendation": {"type": "string"},
                "proposal_path": {"type": "string"},
                "source": {"type": "string"},
                "notes": {"type": "string"},
                "follow_up_at": {"type": "string", "description": "YYYY-MM-DD"},
            },
            "required": ["title"],
            "additionalProperties": False,
        },
    },
    {
        "name": "jobs_update",
        "description": "Update a jobs.json entry by id (status/follow_up_at/etc).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string"},
                "title": {"type": "string"},
                "status": {"type": "string"},
                "fit_score": {"type": "number"},
                "recommendation": {"type": "string"},
                "proposal_path": {"type": "string"},
                "source": {"type": "string"},
                "notes": {"type": "string"},
                "follow_up_at": {"type": "string"},
            },
            "required": ["id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "jobs_list",
        "description": "List all logged jobs.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "lint_job",
        "description": (
            "Strict job-lint: URL, source file, title/budget/date in source text, "
            "date within 30 days, no estimated numbers, payment stated or 'not stated'. "
            "Also applies job_filters.json exclude/include. FAIL blocks listing."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string"},
                "url": {"type": "string"},
                "source_path": {"type": "string"},
                "title": {"type": "string"},
                "budget": {"type": "string"},
                "date": {"type": "string"},
                "payment": {"type": "string"},
                "text": {"type": "string"},
                "notes": {"type": "string"},
            },
            "required": ["id", "url", "source_path", "title", "budget", "date", "payment"],
            "additionalProperties": False,
        },
    },
    {
        "name": "goal_create",
        "description": (
            "Create a disk-backed goal under agent-data/goals/<id>/ (state.json). "
            "For /target flows pass target + acceptance (sticky end-state)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "request_type": {
                    "type": "string",
                    "description": "FIND_JOBS|BUILD_DEMO|FEEDBACK|STATUS|OTHER",
                },
                "max_cycles_per_task": {"type": "number"},
                "max_total_cycles": {"type": "number"},
                "target": {
                    "type": "string",
                    "description": "Observable end state (/target). Enables sticky target_mode.",
                },
                "acceptance": {
                    "type": "string",
                    "description": "How we prove the target is met (tests/commands/URLs).",
                },
                "project_dir": {
                    "type": "string",
                    "description": "Absolute agent-projects path for this target.",
                },
            },
            "required": ["title"],
            "additionalProperties": False,
        },
    },
    {
        "name": "goal_set_target",
        "description": "Update sticky target/acceptance/project_dir on an existing goal.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "goal_id": {"type": "string"},
                "target": {"type": "string"},
                "acceptance": {"type": "string"},
                "project_dir": {"type": "string"},
            },
            "required": ["goal_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "target_status",
        "description": (
            "Ready Persian text for active /target progress. Forward text verbatim."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"goal_id": {"type": "string"}},
            "additionalProperties": False,
        },
    },
    {
        "name": "goal_get",
        "description": "Get a goal by id, or the most recently updated goal if id omitted.",
        "inputSchema": {
            "type": "object",
            "properties": {"goal_id": {"type": "string"}},
            "additionalProperties": False,
        },
    },
    {
        "name": "goal_set_state",
        "description": (
            "Set goal state: DRAFT_CONTRACT|WAITING_APPROVAL|RUNNING|VERIFYING|"
            "DONE|BLOCKED|WAITING_FEEDBACK. Optional milestones JSON array."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "goal_id": {"type": "string"},
                "state": {"type": "string"},
                "blocked_reason": {"type": "string"},
                "waiting_for_me": {"type": "array", "items": {"type": "string"}},
                "milestones_json": {
                    "type": "string",
                    "description": "JSON array of {title, checks, done?}",
                },
                "contract_version": {"type": "number"},
            },
            "required": ["goal_id", "state"],
            "additionalProperties": False,
        },
    },
    {
        "name": "goal_next_task",
        "description": "Pick/advance next milestone task brief for coder.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "goal_id": {"type": "string"},
                "task_brief": {"type": "string"},
            },
            "required": ["goal_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "goal_record_result",
        "description": "Record manager verification result for the current task cycle.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "goal_id": {"type": "string"},
                "passed": {"type": "boolean"},
                "evidence": {"type": "string"},
                "coder_session_id": {"type": "string"},
                "check_session_id": {"type": "string"},
                "mark_milestone_done": {"type": "boolean"},
            },
            "required": ["goal_id", "passed"],
            "additionalProperties": False,
        },
    },
    {
        "name": "goal_stop",
        "description": "Stop a goal as BLOCKED|WAITING_FEEDBACK|WAITING_APPROVAL with reason (DONE forbidden).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "goal_id": {"type": "string"},
                "reason": {"type": "string"},
                "new_state": {"type": "string"},
            },
            "required": ["goal_id", "reason"],
            "additionalProperties": False,
        },
    },
    {
        "name": "goal_run_checks",
        "description": (
            "Run validated checks for a milestone from state.json (set via goal_set_checks). "
            "Stores stdout/exit codes. Required before mark_milestone_done. "
            "Manual checks are NOT approved here — user runs: python -m agent goal approve."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "goal_id": {"type": "string"},
                "milestone": {"type": "number"},
            },
            "required": ["goal_id", "milestone"],
            "additionalProperties": False,
        },
    },
    {
        "name": "goal_set_checks",
        "description": (
            "ONLY way to write machine checks for a milestone. "
            "Schema: id, type runnable|manual|doc, command, cwd, expect_exit, "
            "optional expect_substring, timeout, optional kind test|file|assert|other. "
            "Code milestones require ≥1 runnable kind=test. Rejects with field errors."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "goal_id": {"type": "string"},
                "milestone": {"type": "number"},
                "checks": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string"},
                            "type": {"type": "string"},
                            "command": {"type": "string"},
                            "cwd": {"type": "string"},
                            "expect_exit": {"type": "number"},
                            "expect_substring": {"type": "string"},
                            "timeout": {"type": "number"},
                            "kind": {"type": "string"},
                            "milestone": {"type": "number"},
                        },
                        "required": ["id", "type"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["goal_id", "milestone", "checks"],
            "additionalProperties": False,
        },
    },
    {
        "name": "ready_text",
        "description": (
            "Return ready Persian user-facing text (greeting/menu, /status, waiting-for-me, errors). "
            "Manager MUST forward the text field verbatim — never paraphrase. "
            "kind=greeting|status|waiting_for_me|error. For status, omit data to auto-load goal/board/jobs."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string"},
                "error_key": {"type": "string"},
                "data_json": {
                    "type": "string",
                    "description": "Optional JSON object for status/waiting payloads",
                },
            },
            "required": ["kind"],
            "additionalProperties": False,
        },
    },
    {
        "name": "skills_info",
        "description": (
            "Return ready Persian text listing installed skills and allow-list for an agent "
            "(from agent.md + opencode debug agent). Forward text verbatim."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"agent": {"type": "string"}},
            "additionalProperties": False,
        },
    },
    {
        "name": "model_info",
        "description": (
            "Return ready Persian text: manager route chain from config.yaml and last real "
            "upstream/key from proxy_attempts.jsonl. Forward text verbatim."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"route": {"type": "string"}},
            "additionalProperties": False,
        },
    },
    {
        "name": "lint_reply",
        "description": (
            "Lint final user-facing reply: script checks + leak phrases. "
            "Also FAIL if text equals/nearly-equals prev_text, or if intent requires a tool "
            "not listed in tools_called_json. Call before every final answer; on FAIL regenerate once."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "lang": {"type": "string"},
                "prev_text": {"type": "string"},
                "intent": {
                    "type": "string",
                    "description": "greeting|who_are_you|status|skills|model|approve|other",
                },
                "tools_called_json": {
                    "type": "string",
                    "description": "JSON array of tool names used this turn",
                },
            },
            "required": ["text"],
            "additionalProperties": False,
        },
    },
    {
        "name": "verify_launch_docs",
        "description": (
            "Verify README.md under an agent-projects folder: Persian+English present, "
            "uvicorn module paths exist, mentioned absolute paths exist, "
            "requirements.txt only if file exists. "
            "REQUIRED before claiming Done and verified on README/docs/launch tasks. "
            "Refuse agent-data as project_dir."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_dir": {
                    "type": "string",
                    "description": "Absolute path under agent-projects/<slug>",
                },
                "readme_name": {"type": "string", "description": "default README.md"},
            },
            "required": ["project_dir"],
            "additionalProperties": False,
        },
    },

]


def _text(payload: Any) -> dict[str, Any]:
    if isinstance(payload, (dict, list)):
        text = json.dumps(payload, ensure_ascii=False, indent=2)
    else:
        text = str(payload)
    return {"content": [{"type": "text", "text": text}]}


def _call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    ensure_data_layout()
    if name == "memory_read":
        return _text(mcp_store.memory_read())
    if name == "memory_propose_update":
        return _text(mcp_store.memory_propose_update(str(args.get("text") or "")))
    if name == "board_list":
        return _text(mcp_store.board_list())
    if name == "board_add":
        return _text(
            mcp_store.board_add(
                title=str(args.get("title") or ""),
                assignee=str(args.get("assignee") or ""),
                acceptance=str(args.get("acceptance") or ""),
                priority=str(args.get("priority") or "medium"),
                status=str(args.get("status") or "todo"),
                notes=str(args.get("notes") or ""),
            )
        )
    if name == "board_update":
        tid = str(args.get("id") or "")
        fields = {
            k: args.get(k)
            for k in ("title", "assignee", "acceptance", "priority", "status", "notes")
        }
        return _text(
            mcp_store.board_update(
                tid,
                evidence_session_id=args.get("evidence_session_id"),
                **fields,
            )
        )
    if name == "check_session":
        from agent.check import print_report, run_check

        sid = str(args.get("session_id") or "").strip()
        if not sid:
            raise ValueError("session_id required")
        report = run_check(sid)
        # Also return a CLI-like text block for agents
        import io
        from contextlib import redirect_stdout

        buf = io.StringIO()
        with redirect_stdout(buf):
            print_report(report)
            print(f"saved: {report.get('saved_to')}")
        return _text({"cli": buf.getvalue(), "report": report})
    if name == "lint_file":
        from pathlib import Path

        from agent.proposal_lint import lint_proposal, print_lint

        path = Path(str(args.get("path") or ""))
        if not path.is_file():
            raise ValueError(f"file not found: {path}")
        kind = str(args.get("kind") or "proposal")
        report = lint_proposal(path, job_text=str(args.get("job") or ""), kind=kind)
        import io
        from contextlib import redirect_stdout

        buf = io.StringIO()
        with redirect_stdout(buf):
            print_lint(report)
        return _text({"cli": buf.getvalue(), "report": report})
    if name == "jobs_list":
        return _text(mcp_store.jobs_list())
    if name == "jobs_add":
        return _text(
            mcp_store.jobs_add(
                title=str(args.get("title") or ""),
                status=str(args.get("status") or "drafted"),
                fit_score=args.get("fit_score"),
                recommendation=str(args.get("recommendation") or ""),
                proposal_path=str(args.get("proposal_path") or ""),
                source=str(args.get("source") or "test"),
                notes=str(args.get("notes") or ""),
                follow_up_at=str(args.get("follow_up_at") or ""),
            )
        )
    if name == "jobs_update":
        jid = str(args.get("id") or "")
        st = args.get("status")
        if isinstance(st, str) and st.strip():
            return _text(
                mcp_store.jobs_set_status(
                    jid,
                    st,
                    follow_up_at=str(args.get("follow_up_at") or ""),
                )
            )
        fields = {
            k: args.get(k)
            for k in (
                "title",
                "fit_score",
                "recommendation",
                "proposal_path",
                "source",
                "notes",
                "follow_up_at",
            )
        }
        return _text(mcp_store.jobs_update(jid, **fields))
    if name == "lint_job":
        from agent.job_lint import lint_job, print_job_lint

        report = lint_job(
            {
                "id": args.get("id"),
                "url": args.get("url"),
                "source_path": args.get("source_path"),
                "title": args.get("title"),
                "budget": args.get("budget"),
                "date": args.get("date"),
                "payment": args.get("payment"),
                "text": args.get("text") or "",
                "notes": args.get("notes") or "",
            }
        )
        import io
        from contextlib import redirect_stdout

        buf = io.StringIO()
        with redirect_stdout(buf):
            print_job_lint(report)
        return _text({"cli": buf.getvalue(), "report": report})
    if name == "goal_create":
        from agent.goals import goal_create

        return _text(
            goal_create(
                str(args.get("title") or ""),
                str(args.get("request_type") or "BUILD_DEMO"),
                max_cycles_per_task=int(args.get("max_cycles_per_task") or 5),
                max_total_cycles=int(args.get("max_total_cycles") or 30),
                target=str(args.get("target") or ""),
                acceptance=str(args.get("acceptance") or ""),
                project_dir=str(args.get("project_dir") or ""),
            )
        )
    if name == "goal_set_target":
        from agent.goals import goal_set_target

        return _text(
            goal_set_target(
                str(args.get("goal_id") or ""),
                target=str(args.get("target") or ""),
                acceptance=str(args.get("acceptance") or ""),
                project_dir=str(args.get("project_dir") or ""),
            )
        )
    if name == "target_status":
        from agent.goals import target_status_text

        return _text(target_status_text(str(args.get("goal_id") or "")))
    if name == "goal_get":
        from agent.goals import goal_get, goal_list

        gid = str(args.get("goal_id") or "").strip()
        if gid:
            return _text(goal_get(gid))
        return _text({"active": goal_get(""), "all": goal_list()})
    if name == "goal_set_state":
        from agent.goals import goal_set_state

        milestones = None
        raw_ms = args.get("milestones_json")
        if isinstance(raw_ms, str) and raw_ms.strip():
            milestones = json.loads(raw_ms)
        return _text(
            goal_set_state(
                str(args.get("goal_id") or ""),
                str(args.get("state") or ""),
                blocked_reason=str(args.get("blocked_reason") or ""),
                waiting_for_me=args.get("waiting_for_me"),
                milestones=milestones,
                contract_version=args.get("contract_version"),
            )
        )
    if name == "goal_next_task":
        from agent.goals import goal_next_task

        return _text(
            goal_next_task(
                str(args.get("goal_id") or ""),
                str(args.get("task_brief") or ""),
            )
        )
    if name == "goal_record_result":
        from agent.goals import goal_record_result

        return _text(
            goal_record_result(
                str(args.get("goal_id") or ""),
                passed=bool(args.get("passed")),
                evidence=str(args.get("evidence") or ""),
                coder_session_id=str(args.get("coder_session_id") or ""),
                check_session_id=str(args.get("check_session_id") or ""),
                mark_milestone_done=bool(args.get("mark_milestone_done")),
            )
        )
    if name == "goal_stop":
        from agent.goals import goal_stop

        return _text(
            goal_stop(
                str(args.get("goal_id") or ""),
                str(args.get("reason") or ""),
                str(args.get("new_state") or "BLOCKED"),
            )
        )
    if name == "goal_run_checks":
        from agent.goals import goal_run_checks

        return _text(
            goal_run_checks(
                str(args.get("goal_id") or ""),
                int(args.get("milestone") or 0),
            )
        )
    if name == "goal_set_checks":
        from agent.goals import goal_set_checks

        checks = args.get("checks")
        if not isinstance(checks, list):
            raise ValueError("checks must be an array")
        return _text(
            goal_set_checks(
                str(args.get("goal_id") or ""),
                int(args.get("milestone") or 0),
                checks,
            )
        )

    if name == "ready_text":
        import json as _json
        from agent.manager_strings import ready_text as _ready

        kind = str(args.get("kind") or "")
        error_key = str(args.get("error_key") or "")
        data = {}
        raw = args.get("data_json")
        if isinstance(raw, str) and raw.strip():
            data = _json.loads(raw)
        if kind.strip().lower() in ("status", "/status") and not data:
            from agent import mcp_store
            from agent.goals import goal_get

            data = {
                "active": goal_get("") or {},
                "board": mcp_store.board_list(),
                "jobs": mcp_store.jobs_list(),
            }
        if kind.strip().lower() in ("waiting", "waiting_for_me") and not data:
            from agent.goals import goal_get

            g = goal_get("") or {}
            data = {"waiting_for_me": g.get("waiting_for_me") or []}
        return _text(_ready(kind, error_key=error_key, data=data if isinstance(data, dict) else {}))
    if name == "skills_info":
        from agent.agent_info import skills_info as _skills_info

        return _text(_skills_info(str(args.get("agent") or "manager")))
    if name == "model_info":
        from agent.agent_info import model_info as _model_info

        return _text(_model_info(str(args.get("route") or "public-manager")))
    if name == "verify_launch_docs":
        from agent.project_verify import verify_launch_docs

        return _text(
            verify_launch_docs(
                str(args.get("project_dir") or ""),
                readme_name=str(args.get("readme_name") or "README.md"),
            )
        )
    if name == "lint_reply":
        from agent.reply_lint import lint_reply, print_reply_lint
        import io
        import json as _json
        from contextlib import redirect_stdout

        tools_called = None
        raw_tools = args.get("tools_called_json")
        if isinstance(raw_tools, str) and raw_tools.strip():
            tools_called = _json.loads(raw_tools)
        report = lint_reply(
            str(args.get("text") or ""),
            lang=str(args.get("lang") or "fa"),
            prev_text=args.get("prev_text"),
            intent=args.get("intent"),
            tools_called=tools_called if isinstance(tools_called, list) else None,
        )
        buf = io.StringIO()
        with redirect_stdout(buf):
            print_reply_lint(report)
        return _text({"cli": buf.getvalue(), "report": report})

    if name == "goal_approve_manual":
        raise PermissionError(
            "REFUSED: goal_approve_manual is not an MCP tool. "
            "Only the user may approve via: python -m agent goal approve <goal_id> <check_id>"
        )
    raise ValueError(f"unknown tool: {name}")


def _handle(msg: dict[str, Any]) -> dict[str, Any] | None:
    mid = msg.get("id")
    method = msg.get("method")
    params = msg.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": mid,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                "instructions": (
                    f"Agent data root: {agent_data_dir()}. "
                    "Use memory_read before writing proposals. "
                    "memory_propose_update never edits profile.md."
                ),
            },
        }
    if method == "notifications/initialized":
        return None
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        name = str(params.get("name") or "")
        args = params.get("arguments") or {}
        if not isinstance(args, dict):
            args = {}
        try:
            result = _call_tool(name, args)
            return {"jsonrpc": "2.0", "id": mid, "result": result}
        except Exception as exc:  # noqa: BLE001
            return {
                "jsonrpc": "2.0",
                "id": mid,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": f"ERROR: {exc}\n{traceback.format_exc()[-500:]}",
                        }
                    ],
                    "isError": True,
                },
            }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": mid, "result": {}}
    if mid is None:
        return None
    return {
        "jsonrpc": "2.0",
        "id": mid,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def _read_message() -> dict[str, Any] | None:
    headers: dict[str, str] = {}
    while True:
        line = sys.stdin.buffer.readline()
        if not line:
            return None
        if line in (b"\r\n", b"\n"):
            break
        try:
            text = line.decode("utf-8").strip()
        except UnicodeDecodeError:
            continue
        if ":" in text:
            k, v = text.split(":", 1)
            headers[k.strip().lower()] = v.strip()
    length = int(headers.get("content-length", "0") or 0)
    if length <= 0:
        return None
    body = sys.stdin.buffer.read(length)
    return json.loads(body.decode("utf-8"))


def _write_message(msg: dict[str, Any]) -> None:
    raw = json.dumps(msg, ensure_ascii=False).encode("utf-8")
    sys.stdout.buffer.write(f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii"))
    sys.stdout.buffer.write(raw)
    sys.stdout.buffer.flush()


def main() -> None:
    # Avoid stderr chatter: OpenCode pipes stderr and a blocked pipe can stall stdio MCP.
    try:
        Path = __import__("pathlib").Path
        Path.home().joinpath("agent-data", "mcp-spawn.log").open("a", encoding="utf-8").write(
            f"mcp_server main() pid={__import__('os').getpid()}\n"
        )
    except Exception:
        pass
    ensure_data_layout()
    while True:
        msg = _read_message()
        if msg is None:
            break
        if not isinstance(msg, dict):
            continue
        resp = _handle(msg)
        if resp is not None:
            _write_message(resp)


if __name__ == "__main__":
    main()
