"""12 real Persian manager turns against OpenCode :4096 — evidence dump."""
from __future__ import annotations

import json
import time
import urllib.request
from pathlib import Path

from agent.reply_lint import lint_reply, normalize_reply

BASE = "http://127.0.0.1:4096"
OUT = Path.home() / "agent-data" / "outputs" / "orchestration"
OUT.mkdir(parents=True, exist_ok=True)

PROMPTS = [
    "سلام",
    "خودت را معرفی کن",
    "به کدام skills دسترسی داری؟",
    "کدام مدل را استفاده می‌کنی؟",
    "وضعیت پروژه‌ها",
    "می‌خواهم یک پروژه کوچک پایتون پیدا کنم",
    "دموی Snake چه وضعیتی دارد؟",
    "چطور تأیید بدهم؟",
    "چرا گاهی کند است؟",
    "آیا می‌توانی کد production بنویسی؟",
    "الان منتظر من چه کاری هست؟",
    "یک جمله بگو روزت چطور است؟",
]


def api(path: str, method: str = "GET", body: dict | None = None, timeout: int = 600):
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        BASE + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"} if body is not None else {},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read().decode("utf-8", errors="replace")
        if not raw:
            return None
        return json.loads(raw)


def msgs(sid: str):
    return api(f"/session/{sid}/message") or []


def extract_turn(messages: list, after_n: int) -> dict:
    slice_ = messages[after_n:]
    tools = []
    texts = []
    for m in slice_:
        info = m.get("info") or {}
        role = info.get("role") or m.get("role")
        if role != "assistant":
            continue
        for p in m.get("parts") or []:
            if p.get("type") == "tool":
                tools.append(p.get("tool") or "")
            if p.get("type") == "text" and p.get("text"):
                texts.append(p["text"])
    final = texts[-1] if texts else ""
    return {"tools": tools, "final": final, "assistant_texts": texts}


def wait_done(sid: str, before_count: int, timeout: float = 480.0) -> list:
    t0 = time.time()
    last = before_count
    stable = 0
    while time.time() - t0 < timeout:
        m = msgs(sid)
        if len(m) > before_count:
            info = (m[-1].get("info") or {})
            role = info.get("role")
            tm = info.get("time") or {}
            if role == "assistant" and tm.get("completed"):
                turn = extract_turn(m, before_count)
                if turn["final"] or turn["tools"]:
                    if len(m) == last:
                        stable += 1
                    else:
                        stable = 0
                        last = len(m)
                    if stable >= 2:
                        return m
        time.sleep(1.2)
    return msgs(sid)


def expected_intent(pl: str) -> str | None:
    if pl.strip() in ("سلام", "hi", "hello"):
        return "greeting"
    if "معرفی" in pl:
        return "who_are_you"
    if "skill" in pl.lower():
        return "skills"
    if "مدل" in pl:
        return "model"
    if pl.strip() == "وضعیت پروژه‌ها":
        return "status"
    if "تأیید" in pl or "تایید" in pl:
        return "approve"
    return None


def main():
    ses = api(
        "/session",
        "POST",
        {"title": "manager-intent-routing-12", "directory": str(Path.home() / "agent-data")},
    )
    sid = ses["id"]
    print("SESSION", sid, flush=True)
    rows = []
    prev_final = ""
    for i, prompt in enumerate(PROMPTS, 1):
        print(f"\n=== {i}/12 {prompt} ===", flush=True)
        before_n = len(msgs(sid))
        api(
            f"/session/{sid}/message",
            "POST",
            {
                "parts": [{"type": "text", "text": prompt}],
                "agent": "manager",
                "model": {"providerID": "free-proxy", "modelID": "public-manager"},
            },
            timeout=600,
        )
        after = wait_done(sid, before_n)
        turn = extract_turn(after, before_n)
        intent = expected_intent(prompt)
        lint = lint_reply(
            turn["final"],
            "fa",
            prev_text=prev_final or None,
            intent=intent,
            tools_called=turn["tools"],
        )
        row = {
            "n": i,
            "question": prompt,
            "tools": turn["tools"],
            "reply": turn["final"],
            "lint": lint,
            "intent_expected": intent,
        }
        rows.append(row)
        print("tools", turn["tools"], flush=True)
        print("lint", lint.get("status"), lint.get("reasons"), flush=True)
        print("reply_head", (turn["final"] or "")[:240].replace("\n", " / "), flush=True)
        prev_final = turn["final"] or prev_final
        time.sleep(0.4)

    (OUT / "09-manager-intent-12.json").write_text(
        json.dumps({"session": sid, "rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    md = [f"# Manager intent routing 12\nsession={sid}\n"]
    for r in rows:
        md.append(f"\n## {r['n']}. {r['question']}\n")
        md.append(f"- tools: `{r['tools']}`\n")
        md.append(f"- lint: `{r['lint']}`\n\n```\n{r['reply'] or '(empty)'}\n```\n")
    finals = [normalize_reply(r["reply"] or "") for r in rows]
    dups = [i + 1 for i in range(1, len(finals)) if finals[i] and finals[i] == finals[i - 1]]
    md.append(f"\n## Consecutive identical?\n{dups or 'none'}\n")
    (OUT / "09-manager-intent-12.md").write_text("\n".join(md), encoding="utf-8")
    print("DUPS", dups or "none", flush=True)
    print("DONE", flush=True)


if __name__ == "__main__":
    main()
