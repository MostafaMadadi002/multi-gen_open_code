from pathlib import Path

p = Path("agent/mcp_server.py")
t = p.read_text(encoding="utf-8")

# Update lint_reply schema
old_lint = '''    {
        "name": "lint_reply",
        "description": (
            "Lint final user-facing reply: only Persian/Arabic script + Latin + digits + punctuation. "
            "CJK/Cyrillic/Hangul/Vietnamese diacritics and leaked internal phrases = FAIL. "
            "Call before every final answer; on FAIL regenerate once then lint again."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "lang": {"type": "string"},
            },
            "required": ["text"],
            "additionalProperties": False,
        },
    },
'''

new_tools = '''    {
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
'''

if '"name": "skills_info"' not in t:
    if old_lint not in t:
        # try find lint_reply block more loosely
        idx = t.find('"name": "lint_reply"')
        if idx < 0:
            raise SystemExit("lint_reply tool missing")
        # find start of that dict (go back to {)
        start = t.rfind("{", 0, idx)
        # find end of TOOLS before ]\n\n\ndef _text
        end_marker = "\n]\n\n\ndef _text"
        end = t.find(end_marker)
        # replace from start of lint_reply dict through before ]
        # Find ready_text ends then lint - replace lint only
        lint_start = t.rfind("    {\n        \"name\": \"lint_reply\"", 0, end)
        if lint_start < 0:
            raise SystemExit("lint start not found")
        t = t[:lint_start] + new_tools + t[end:]
        print("replaced lint + added skills/model tools")
    else:
        t = t.replace(old_lint, new_tools, 1)
        print("replaced via exact old_lint")
else:
    print("skills_info already in TOOLS")

# handlers
old_handler = '''    if name == "lint_reply":
        from agent.reply_lint import lint_reply, print_reply_lint
        import io
        from contextlib import redirect_stdout

        report = lint_reply(str(args.get("text") or ""), lang=str(args.get("lang") or "fa"))
        buf = io.StringIO()
        with redirect_stdout(buf):
            print_reply_lint(report)
        return _text({"cli": buf.getvalue(), "report": report})
'''

new_handler = '''    if name == "skills_info":
        from agent.agent_info import skills_info as _skills_info

        return _text(_skills_info(str(args.get("agent") or "manager")))
    if name == "model_info":
        from agent.agent_info import model_info as _model_info

        return _text(_model_info(str(args.get("route") or "public-manager")))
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
'''

if 'if name == "skills_info":' not in t:
    if old_handler not in t:
        raise SystemExit("old lint handler missing")
    t = t.replace(old_handler, new_handler, 1)
    print("handlers updated")
else:
    print("handlers already")

p.write_text(t, encoding="utf-8")
import ast
ast.parse(t)
print("syntax ok")
