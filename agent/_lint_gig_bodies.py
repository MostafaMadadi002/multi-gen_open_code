from pathlib import Path
import json, re
from agent.reply_lint import lint_reply
gigs = json.loads(Path.home().joinpath("agent-data/outputs/orchestration/06-marketer-gig-samples.json").read_text(encoding="utf-8"))
for g in gigs:
    final = g.get("final") or ""
    # extract Persian gig paragraphs roughly between --- fences or first long Persian block
    parts = [p.strip() for p in re.split(r"\n---\n", final) if p.strip()]
    candidates = [p for p in parts if re.search(r"[\u0600-\u06FF]", p) and "Done and verified" not in p and "**Plan" not in p]
    body = max(candidates, key=len) if candidates else final
    # drop lines mentioning agent-data
    body2 = "\n".join(ln for ln in body.splitlines() if "agent-data" not in ln.lower())
    report = lint_reply(body2, "fa")
    print("sample", g["n"], "whole", (g.get("lint") or {}).get("status"), "body", report["status"], report.get("reasons"), "chars", report.get("chars"))
    print(body2[:500])
    print("---")
