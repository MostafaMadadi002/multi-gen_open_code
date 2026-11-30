from pathlib import Path
import json
try:
    import yaml
except ImportError:
    yaml = None
from agent.settings import load_config

cfg = load_config()
rows = []
for name in ["manager", "coder", "marketer"]:
    p = Path(rf"C:\Users\Mostafa_Madadi\.config\opencode\agents\{name}.md")
    t = p.read_text(encoding="utf-8")
    model = [ln.split(":", 1)[1].strip() for ln in t.splitlines() if ln.startswith("model:")][0]
    mid = model.split("/")[-1]
    m = (cfg.get("models") or {}).get(mid) or {}
    chain = [f"{m.get('upstream')}/{m.get('upstream_model')}"]
    for fb in m.get("fallback") or []:
        chain.append(f"{fb.get('upstream')}/{fb.get('upstream_model')}")
    rows.append({"agent": name, "opencode_model": model, "route": mid, "chain": chain})
out = Path.home() / "agent-data/outputs/orchestration/08-route-table.json"
out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(rows, ensure_ascii=False, indent=2))
mt = Path(r"C:\Users\Mostafa_Madadi\.config\opencode\agents\manager.md").read_text(encoding="utf-8")
print("HAS lint_reply", "lint_reply" in mt)
print("HAS ready_text", "ready_text" in mt)
print("HAS public-manager", "public-manager" in mt)
