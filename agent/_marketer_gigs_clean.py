from __future__ import annotations
import json, subprocess, time, urllib.request
from pathlib import Path
from agent.reply_lint import lint_reply
OC = Path(r"C:\Users\Mostafa_Madadi\AppData\Roaming\npm\opencode.cmd")
BASE = "http://127.0.0.1:4096"
OUT = Path.home() / "agent-data" / "outputs" / "orchestration"
AGENT_DATA = Path.home() / "agent-data"

def api(path):
    with urllib.request.urlopen(BASE + path, timeout=120) as r:
        return json.loads(r.read().decode())

def latest_sid():
    sessions = sorted(api("/session"), key=lambda x: (x.get("time") or {}).get("updated", 0), reverse=True)
    return sessions[0]["id"] if sessions else ""

def final_text(sid):
    msgs = api(f"/session/{sid}/message")
    texts=[]
    tools=[]
    for m in msgs:
        role=(m.get("info") or {}).get("role") or m.get("role")
        if role != "assistant":
            continue
        for p in m.get("parts") or []:
            if p.get("type")=="text" and p.get("text"):
                texts.append(p["text"])
            if p.get("type")=="tool":
                tools.append(p.get("tool"))
    return (texts[-1] if texts else ""), tools

prompt = (
"فقط یک متن gig فارسی 80-120 کلمه برای Python / Telegram bot بنویس. "
"اصطلاحات فنی Latin. قبل از ارسال نهایی agent-data_lint_reply را با lang=fa صدا بزن. "
"پیام نهایی فقط خود متن gig باشد؛ بدون Plan، بدون نام ابزار، بدون Done."
)
rows=[]
for i in range(1,4):
    cmd=[str(OC),"run","--attach",BASE,"--agent","marketer","--model","free-proxy/public-manager","--format","json","--auto",prompt]
    print("RUN gig",i,flush=True)
    subprocess.run(cmd,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=700,cwd=str(AGENT_DATA))
    time.sleep(1)
    sid=latest_sid()
    text, tools = final_text(sid)
    lint=lint_reply(text,"fa") if text else {"status":"FAIL","reasons":["empty"]}
    rows.append({"n":i,"session":sid,"tools":tools,"text":text,"lint":lint})
    print("lint", lint.get("status"), "tools", tools, flush=True)
(OUT/"06-marketer-gig-samples-clean.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf-8")
md=["# Marketer Persian gig samples clean (public-manager)\n"]
for r in rows:
    md.append(f"\n## Sample {r['n']} session={r['session']} lint={r['lint']}\n\n```\n{r['text']}\n```\n")
(OUT/"06-marketer-gig-samples-clean.md").write_text("\n".join(md),encoding="utf-8")
print("DONE",flush=True)
