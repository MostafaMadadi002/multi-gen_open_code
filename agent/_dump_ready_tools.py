from pathlib import Path
import json
from agent.mcp_server import _call_tool
from agent.reply_lint import lint_reply

OUT = Path.home() / "agent-data" / "outputs" / "orchestration"
OUT.mkdir(parents=True, exist_ok=True)

diag = {
    "session_id": "ses_e0d1a645effe06QPlXG5R1Zb37",
    "title": "مقدمه و قابلیت‌ها",
    "proxy_attempts": [
        {
            "time": "2026-11-19T08:21:46.595760+00:00",
            "route": "public-light",
            "upstream": "openrouter",
            "upstream_model": "nvidia/nemotron-3.5-lightning:free",
            "key": "openrouter",
            "status": "ok",
            "session_id": "ses_e0d1a645effe06QPlXG5R1Zb37",
            "downgraded": False,
        },
        {
            "time": "2026-11-19T08:21:54.503897+00:00",
            "route": "public-light",
            "upstream": "openrouter",
            "upstream_model": "nvidia/nemotron-3.5-lightning:free",
            "key": "openrouter",
            "status": "ok",
            "session_id": "ses_e0d1a645effe06QPlXG5R1Zb37",
            "downgraded": False,
        },
        {
            "time": "2026-11-19T08:22:00.616829+00:00",
            "route": "public-light",
            "upstream": "openrouter",
            "upstream_model": "nvidia/nemotron-3.5-lightning:free",
            "key": "openrouter",
            "status": "ok",
            "session_id": "ses_e0d1a645effe06QPlXG5R1Zb37",
            "downgraded": False,
        },
    ],
    "note": "All greeting turns answered by public-light -> OpenRouter nemotron free (not Gemini).",
}
(OUT / "01-greeting-proxy-diagnose.json").write_text(json.dumps(diag, ensure_ascii=False, indent=2), encoding="utf-8")

# tool outputs
outs = {}
for kind in ("greeting", "status", "waiting_for_me"):
    outs[kind] = json.loads(_call_tool("ready_text", {"kind": kind})["content"][0]["text"])
outs["error_approve_cli"] = json.loads(_call_tool("ready_text", {"kind": "error", "error_key": "approve_cli"})["content"][0]["text"])
outs["lint_on_greeting"] = json.loads(_call_tool("lint_reply", {"text": outs["greeting"]["text"], "lang": "fa"})["content"][0]["text"])
(OUT / "03-ready-text-tool-outputs.json").write_text(json.dumps(outs, ensure_ascii=False, indent=2), encoding="utf-8")
print("diag+tools written")
for k,v in outs.items():
    if k.startswith("lint"): continue
    print("---", k, "---")
    print(v.get("text","")[:500])
    print("lint", lint_reply(v.get("text",""), "fa")["status"])
