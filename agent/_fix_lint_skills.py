from pathlib import Path
p = Path("agent/reply_lint.py")
t = p.read_text(encoding="utf-8")
t = t.replace('    "writing-plans",\n    "brainstorming",\n    "confirmed only",\n', '    "confirmed only",\n')
p.write_text(t, encoding="utf-8")
# also skills_info text should pass lint - test
from agent.agent_info import skills_info, model_info
from agent.reply_lint import lint_reply
s = skills_info("manager")["text"]
m = model_info()["text"]
print("skills lint", lint_reply(s, "fa", intent="skills", tools_called=["skills_info"]))
print("model lint", lint_reply(m, "fa", intent="model", tools_called=["model_info"]))
