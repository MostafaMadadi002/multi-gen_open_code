from __future__ import annotations
import json, subprocess, time, urllib.request
from pathlib import Path
from agent.reply_lint import lint_reply
OC = Path(r"C:\Users\Mostafa_Madadi\AppData\Roaming\npm\opencode.cmd")
BASE = "http://127.0.0.1:4096"
OUT = Path.home() / "agent-data" / "outputs" / "orchestration"
OUT.mkdir(parents=True, exist_ok=True)
AGENT_DATA = Path.home() / "agent-data"

def api(path):
    with urllib.request.urlopen(BASE + path, timeout=120) as r:
        return json.loads(r.read().decode())

def latest_sid():
    sessions = sorted(api("/session"), key=lambda x: (x.get("time") or {}).get("updated", 0), reverse=True)
    return sessions[0]["id"] if sessions else ""

def assistant_blob(sid):
    msgs = api(f"/session/{sid}/message")
    texts=[]; tools=[]
    for m in msgs:
        role=(m.get("info") or {}).get("role") or m.get("role")
        if role != "assistant":
            continue
        for p in m.get("parts") or []:
            if p.get("type")=="text" and p.get("text"):
                texts.append(p["text"])
            if p.get("type")=="tool":
                st=p.get("state") or {}
                tools.append({"tool":p.get("tool"),"status":st.get("status"),"input":st.get("input"),"output":str(st.get("output") or "")[:2000]})
    final = texts[-1] if texts else ""
    return {"texts":texts,"tools":tools,"final":final,"lint":lint_reply(final,"fa") if final else {}}

def run(prompt, agent, model, timeout=700):
    cmd=[str(OC),"run","--attach",BASE,"--agent",agent,"--model",model,"--format","json","--auto",prompt]
    print("RUN",agent,model,prompt[:70],flush=True)
    proc=subprocess.run(cmd,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=timeout,cwd=str(AGENT_DATA))
    print("rc",proc.returncode,flush=True)
    time.sleep(1)
    return latest_sid()

greetings=[]
prompt=("سلام. فقط معرفی و منوی قابلیت‌ها را بده. "
"حتماً agent-data_ready_text kind=greeting را صدا بزن و text را بدون تغییر بفرست. "
"بعد agent-data_lint_reply را روی همان متن نهایی با lang=fa صدا بزن. هیچ متن دیگری اضافه نکن.")
for i in range(1,4):
    sid=run(prompt,"manager","free-proxy/public-manager")
    blob=assistant_blob(sid) if sid else {}
    greetings.append({"n":i,"session":sid,**blob})
    print("greeting",i,"lint",(blob.get("lint") or {}).get("status"),"tools",[t.get("tool") for t in blob.get("tools") or []],flush=True)
(OUT/"07-manager-greetings-after-fix.json").write_text(json.dumps(greetings,ensure_ascii=False,indent=2),encoding="utf-8")
md=["# Manager greetings after fix (3 samples)\n"]
for g in greetings:
    md.append(f"\n## Sample {g['n']} session={g.get('session')}\n")
    md.append(f"tools={[t.get('tool') for t in g.get('tools') or []]}\n")
    md.append(f"lint={g.get('lint')}\n\n```\n{g.get('final') or '(empty)'}\n```\n")
(OUT/"07-manager-greetings-after-fix.md").write_text("\n".join(md),encoding="utf-8")

gig_prompt=("یک متن gig کوتاه فارسی برای خدمات Python / Telegram bot بنویس (حدود 80-120 کلمه). "
"فقط متن gig. بعد agent-data_lint_reply را با lang=fa روی همان متن صدا بزن. اصطلاحات فنی Latin باشند.")
gigs=[]
for i in range(1,4):
    sid=run(gig_prompt,"marketer","free-proxy/public-manager")
    blob=assistant_blob(sid) if sid else {}
    gigs.append({"n":i,"session":sid,**blob})
    print("gig",i,"lint",(blob.get("lint") or {}).get("status"),flush=True)
(OUT/"06-marketer-gig-samples.json").write_text(json.dumps(gigs,ensure_ascii=False,indent=2),encoding="utf-8")
md2=["# Marketer Persian gig samples (public-manager)\n"]
for g in gigs:
    md2.append(f"\n## Sample {g['n']} session={g.get('session')} lint={g.get('lint')}\n\n```\n{g.get('final') or '(empty)'}\n```\n")
(OUT/"06-marketer-gig-samples.md").write_text("\n".join(md2),encoding="utf-8")
print("DONE",flush=True)