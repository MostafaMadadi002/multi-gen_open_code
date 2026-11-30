"""Run /proposal via opencode CLI attach; print session id + assistant text."""

from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:4096"
JOB = (
    "PUBLIC TEST JOB (paraphrased from a public listing; label as test): "
    "Freelance Python developer for technical support of an existing Telegram bot. "
    "Hourly, contractor, may need to sign an NDA, possible participation in testing changes. "
    "Requirements: at least intermediate Python, understanding of the Telegram Bot API, "
    "experience with databases, debugging skills, preferably a framework such as Flask, "
    "aiogram or Telebot."
)


def main() -> int:
    oc = Path(r"C:\Users\Mostafa_Madadi\AppData\Roaming\npm\opencode.cmd")
    if not oc.exists():
        oc = Path(r"C:\Users\Mostafa_Madadi\AppData\Roaming\npm\node_modules\opencode-ai\bin\opencode.exe")
    cmd = [
        str(oc),
        "run",
        "--attach",
        BASE,
        "--agent",
        "freelancer",
        "--model",
        "free-proxy/public-light",
        "--command",
        "proposal",
        "--title",
        "income-proposal-test",
        "--format",
        "json",
        "--auto",
        JOB,
    ]
    print("CMD:", " ".join(cmd[:12]), "...", flush=True)
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600, shell=False)
    print("returncode", proc.returncode)
    out = (proc.stdout or "") + "\n" + (proc.stderr or "")
    Path(r"C:\Users\Mostafa_Madadi\agent-data\outputs\proposals\_proposal_run_log.txt").write_text(
        out[-50000:], encoding="utf-8"
    )
    # find session id from json events
    sid = None
    for line in (proc.stdout or "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        for key in ("sessionID", "sessionId", "session_id"):
            if key in ev:
                sid = ev[key]
        info = ev.get("info") or {}
        if info.get("sessionID"):
            sid = info["sessionID"]
        data = ev.get("data") or {}
        if isinstance(data, dict) and data.get("sessionID"):
            sid = data["sessionID"]
        props = ev.get("properties") or {}
        if isinstance(props, dict) and props.get("sessionID"):
            sid = props["sessionID"]
    print("session_guess", sid)
    if sid:
        time.sleep(1)
        with urllib.request.urlopen(f"{BASE}/session/{sid}/message", timeout=60) as r:
            msgs = json.loads(r.read().decode())
        texts = []
        for m in msgs:
            role = (m.get("info") or {}).get("role") or m.get("role")
            if role != "assistant":
                continue
            for p in m.get("parts") or []:
                if p.get("type") == "text" and p.get("text"):
                    texts.append(p["text"])
        print("\n===== ASSISTANT =====\n")
        print("\n----\n".join(texts)[-20000:])
    else:
        print(out[-8000:])
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
