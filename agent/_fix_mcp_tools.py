from pathlib import Path
p = Path("agent/mcp_server.py")
t = p.read_text(encoding="utf-8")
t = t.replace("    },,\n", "    },\n", 1)
p.write_text(t, encoding="utf-8")
from agent.mcp_server import TOOLS, _call_tool
print([x["name"] for x in TOOLS][-4:])
print(_call_tool("ready_text", {"kind": "greeting"})["content"][0]["text"][:220])
print(_call_tool("lint_reply", {"text": "سلام OK", "lang": "fa"})["content"][0]["text"])
