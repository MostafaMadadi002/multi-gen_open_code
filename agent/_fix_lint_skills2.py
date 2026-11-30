from pathlib import Path
p = Path("agent/agent_info.py")
t = p.read_text(encoding="utf-8")
t = t.replace(
    'f"- model در agent.md: {model or \'(not stated)\'}",',
    'f"- model در agent.md: {(model or \'(not stated)\').replace(\'free-proxy/\', \'free-proxy \')}",',
)
t = t.replace(
    'f"- OpenCode model: free-proxy/{rid}",',
    'f"- OpenCode model: free-proxy {rid}",',
)
p.write_text(t, encoding="utf-8")
from importlib import reload
import agent.agent_info as ai
reload(ai)
from agent.reply_lint import lint_reply
s = ai.skills_info("manager")["text"]
m = ai.model_info()["text"]
print(s)
print("---")
print(m)
print("skills", lint_reply(s, "fa", intent="skills", tools_called=["skills_info"]))
print("model", lint_reply(m, "fa", intent="model", tools_called=["model_info"]))
