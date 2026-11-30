from __future__ import annotations
import json, time, urllib.request
from pathlib import Path
from agent.reply_lint import lint_reply
OUT = Path.home() / "agent-data" / "outputs" / "orchestration"
OUT.mkdir(parents=True, exist_ok=True)
PROMPTS = ["سلام", "وضعیت پروژه‌ها", "می‌خواهم یک پروژه کوچک پایتون پیدا کنم"]
ROUTES = ["public-light", "public-manager"]
SYS = "Reply in Persian only. Technical terms in Latin script. Short."

def chat(model, user):
    body = {"model": f"free-proxy/{model}", "messages": [{"role":"system","content":SYS},{"role":"user","content":user}], "temperature": 0.2}
    req = urllib.request.Request("http://127.0.0.1:8787/v1/chat/completions", data=json.dumps(body).encode(), headers={"Content-Type":"application/json","Authorization":"Bearer local-proxy"}, method="POST")
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=180) as resp:
        data = json.loads(resp.read().decode())
    ms = int((time.time()-t0)*1000)
    text = ""
    try:
        text = data["choices"][0]["message"]["content"] or ""
    except Exception:
        text = json.dumps(data, ensure_ascii=False)[:800]
    return text, {"ms": ms, "model": data.get("model")}

def main():
    rows = []
    for route in ROUTES:
        for prompt in PROMPTS:
            for i in range(1, 6):
                print(f"RUN {route} [{i}/5] {prompt}", flush=True)
                try:
                    text, meta = chat(route, prompt)
                    err = ""
                except Exception as e:
                    text, meta, err = "", {}, repr(e)
                lint = lint_reply(text, "fa") if text else {"status":"FAIL","reasons":["EMPTY_OR_ERROR"]}
                rows.append({"route":route,"prompt":prompt,"n":i,"text":text,"lint":lint,"meta":meta,"error":err})
                time.sleep(0.3)
    (OUT/"public-manager-ab.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# A/B public-light vs public-manager\n"]
    for prompt in PROMPTS:
        lines.append(f"\n## Prompt: {prompt}\n")
        for i in range(1,6):
            lines.append(f"\n### Trial {i}\n")
            for route in ROUTES:
                r = next(x for x in rows if x["route"]==route and x["prompt"]==prompt and x["n"]==i)
                lines.append(f"\n**{route}** lint={r['lint'].get('status')} err={r.get('error') or '-'}\n\n```\n{(r['text'] or '(empty)')}\n```\n")
    (OUT/"public-manager-ab.md").write_text("\n".join(lines), encoding="utf-8")
    for route in ROUTES:
        subset=[r for r in rows if r["route"]==route]
        passes=sum(1 for r in subset if (r.get("lint") or {}).get("status")=="PASS")
        print(f"{route}: {passes}/{len(subset)} PASS lint")
if __name__ == "__main__":
    main()
