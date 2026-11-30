"""Run three /proposal proofs via OpenCode attach (same server as web UI).

Uses --command proposal so agent+model match web slash command.
Records session ids, final proposal paths, lint output, rounds from assistant text.
"""

from __future__ import annotations

import json
import re
import subprocess
import time
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:4096"
OC = Path(r"C:\Users\Mostafa_Madadi\AppData\Roaming\npm\opencode.cmd")
OUT = Path(r"C:\Users\Mostafa_Madadi\agent-data\outputs\proposals")
LOG = OUT / "_web_proposal_proofs.json"

JOBS = [
    {
        "slug": "web-test-telegram-support",
        "title": "income-web-telegram",
        "text": (
            "LABELLED TEST (public-style paraphrase). "
            "Freelance Python developer for technical support of an existing Telegram bot. "
            "Hourly, contractor, may need to sign an NDA, possible participation in testing changes. "
            "Requirements: at least intermediate Python, understanding of the Telegram Bot API, "
            "experience with databases, debugging skills, preferably a framework such as Flask, "
            "aiogram or Telebot."
        ),
    },
    {
        "slug": "web-test-web-scraping",
        "title": "income-web-scraping",
        "text": (
            "LABELLED TEST (public-style paraphrase). "
            "Freelance Python web scraping specialist needed for a short project. "
            "Build a scraper that collects product title, price, and availability from a site "
            "the client will name after NDA, export to CSV daily, and document how to run it. "
            "Budget: hourly contractor. Must handle pagination and simple HTML changes. "
            "Prefer Python; experience with requests/HTML parsing helpful. Remote."
        ),
    },
    {
        "slug": "web-test-django-react",
        "title": "income-web-dashboard",
        "text": (
            "LABELLED TEST (public-style paraphrase). "
            "Freelance full-stack developer for a Django + React admin dashboard. "
            "Need auth (login), a filterable data table, and simple charts on the client's demo data. "
            "Contract / project-based. Stack preference: Django REST API + React front end. "
            "Deliver a working staging deploy and a short README. Remote contractor."
        ),
    },
]


def messages(sid: str):
    with urllib.request.urlopen(f"{BASE}/session/{sid}/message", timeout=120) as r:
        return json.loads(r.read().decode())


def assistant_text(sid: str) -> str:
    chunks = []
    for m in messages(sid):
        role = (m.get("info") or {}).get("role") or m.get("role")
        if role != "assistant":
            continue
        for p in m.get("parts") or []:
            if p.get("type") == "text" and p.get("text"):
                chunks.append(p["text"])
    return "\n\n".join(chunks)


def guess_sid(stdout: str) -> str | None:
    sid = None
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        for container in (ev, ev.get("info") or {}, ev.get("data") or {}, ev.get("properties") or {}):
            if isinstance(container, dict):
                for key in ("sessionID", "sessionId", "session_id"):
                    if container.get(key):
                        sid = container[key]
    return sid


def find_newest_proposal(slug_part: str) -> Path | None:
    cands = sorted(OUT.glob(f"*{slug_part}*.md"), key=lambda p: p.stat().st_mtime, reverse=True)
    if cands:
        return cands[0]
    # fallback: newest md in last 15 minutes mentioning LABELLED TEST
    now = time.time()
    recent = []
    for p in OUT.glob("*.md"):
        if now - p.stat().st_mtime > 900:
            continue
        try:
            t = p.read_text(encoding="utf-8")
        except OSError:
            continue
        if "LABELLED TEST" in t or "PUBLIC TEST" in t or slug_part.replace("-", " ") in t.lower():
            recent.append(p)
    recent.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return recent[0] if recent else None


def run_one(job: dict) -> dict:
    cmd = [
        str(OC),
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
        job["title"],
        "--format",
        "json",
        "--auto",
        job["text"],
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    sid = guess_sid(proc.stdout or "")
    text = assistant_text(sid) if sid else (proc.stdout or "")[-8000:]
    rounds = None
    m = re.search(r"(?i)(?:lint\s+)?rounds?\s*(?:used|needed)?\s*[:=]?\s*(\d+)", text)
    if m:
        rounds = int(m.group(1))
    elif re.search(r"(?i)first\s+attempt|pass(?:ed)?\s+on\s+first", text):
        rounds = 1
    path = find_newest_proposal(job["slug"].replace("web-test-", ""))
    # also search by keywords
    if path is None:
        path = find_newest_proposal(job["slug"])
    lint_out = ""
    if path and path.exists():
        lint = subprocess.run(
            [
                "python",
                "-m",
                "agent",
                "proposal-lint",
                str(path),
                "--kind",
                "proposal",
                "--job",
                job["text"][:500],
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
        lint_out = (lint.stdout or "") + (lint.stderr or "")
    return {
        "job": job["slug"],
        "session_id": sid,
        "returncode": proc.returncode,
        "proposal_path": str(path) if path else None,
        "lint": lint_out,
        "rounds_guess": rounds,
        "assistant_tail": text[-6000:],
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    results = []
    for job in JOBS:
        print("===", job["slug"], flush=True)
        results.append(run_one(job))
        LOG.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps([{k: r[k] for k in ("job", "session_id", "proposal_path", "rounds_guess")} for r in results], indent=2))


if __name__ == "__main__":
    main()
