"""Playwright screenshots + 3 /proposal runs (lint without manual nudge)."""

from __future__ import annotations

import asyncio
import base64
import json
import time
import urllib.request
from pathlib import Path

from playwright.async_api import async_playwright

AGENT_DATA = Path.home() / "agent-data"
OUT = AGENT_DATA / "outputs" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)
BASE = "http://127.0.0.1:4096"
DIR = str(AGENT_DATA)
DIR_ENC = base64.urlsafe_b64encode(DIR.encode("utf-8")).decode("ascii").rstrip("=")
SESSION_URL = f"{BASE}/{DIR_ENC}/session"

JOBS = [
    (
        "ui-proof-telegram",
        "LABELLED TEST UI1. Freelance Python hourly support for an existing Telegram bot. "
        "Need debugging, Bot API, databases. Contractor.",
    ),
    (
        "ui-proof-scrape",
        "LABELLED TEST UI2. Freelance Python web scraping. Collect title/price/availability, "
        "CSV export daily, short README. Hourly contractor. Remote.",
    ),
    (
        "ui-proof-dash",
        "LABELLED TEST UI3. Freelance Django + React admin dashboard. Auth, filterable table, "
        "charts on demo data. Project-based remote. Staging deploy + README.",
    ),
]

PROMPT_PREFIX = (
    "Run the full freelancer flow on this job text. Draft only — do not send or apply anywhere.\n\n"
)


def api_json(path: str, method: str = "GET", body: dict | None = None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(
        BASE + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"} if body else {},
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        raw = r.read().decode()
        return json.loads(raw) if raw else {}


def count_lint(sid: str) -> int:
    msgs = api_json(f"/session/{sid}/message")
    n = 0
    for m in msgs:
        for p in m.get("parts") or []:
            if p.get("type") == "tool" and "lint" in str(p.get("tool") or "").lower():
                n += 1
    return n


def wait_done(sid: str, timeout_s: float = 420) -> int:
    deadline = time.time() + timeout_s
    last = 0
    while time.time() < deadline:
        time.sleep(4)
        last = count_lint(sid)
        msgs = api_json(f"/session/{sid}/message")
        for m in reversed(msgs):
            info = m.get("info") or {}
            if info.get("role") == "assistant" and (info.get("time") or {}).get("completed"):
                # ensure tools flushed
                time.sleep(2)
                return count_lint(sid)
    return last


async def main() -> None:
    print("SESSION_URL", SESSION_URL)
    results = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page(viewport={"width": 1400, "height": 900})

        # --- Shot 1: agent-data project session surface ---
        await page.goto(SESSION_URL, wait_until="domcontentloaded", timeout=60000)
        await page.wait_for_timeout(4000)
        # Try open/add project control if visible
        for label in ("New project", "Add project", "Open"):
            loc = page.get_by_text(label, exact=False)
            if await loc.count() > 0:
                try:
                    await loc.first.click(timeout=2000)
                    await page.wait_for_timeout(1000)
                    # type path into any search/folder field
                    box = page.locator("input").first
                    if await box.count():
                        await box.fill(DIR)
                        await page.wait_for_timeout(800)
                        await page.keyboard.press("Enter")
                        await page.wait_for_timeout(1500)
                except Exception as exc:  # noqa: BLE001
                    print("project click note:", exc)
                break
        await page.goto(SESSION_URL, wait_until="domcontentloaded", timeout=60000)
        await page.wait_for_timeout(3000)
        await page.screenshot(path=str(OUT / "01_agent_data_project.png"), full_page=True)
        print("shot1 ok")

        # --- Shot 2: /proposal in composer ---
        ph = page.get_by_placeholder("Ask anything")
        if await ph.count() == 0:
            # fallback: any visible textbox
            ph = page.locator("[contenteditable='true'], textarea, div[role='textbox']").first
        await ph.click()
        await page.keyboard.type("/proposal ", delay=30)
        await page.wait_for_timeout(1000)
        await page.screenshot(path=str(OUT / "02_proposal_slash.png"), full_page=True)
        print("shot2 ok")

        # --- 3 proposal runs via same agent/model/command body as web /proposal ---
        for slug, job in JOBS:
            t0 = time.time()
            ses = api_json(
                "/session",
                "POST",
                {"title": slug, "directory": DIR},
            )
            sid = ses["id"]
            # Same expansion shape as OpenCode /proposal command (agent+model from frontmatter)
            text = (
                PROMPT_PREFIX
                + job
                + "\n\n"
                "Mandatory: memory_read → draft → save → agent-data_lint_file kind=proposal "
                "(revise up to 3 times) → only then jobs_add. Never ask me to lint. "
                "End with lint rounds + PASS/FAIL lines."
            )
            payload = {
                "parts": [{"type": "text", "text": text}],
                "agent": "freelancer",
                "model": {"providerID": "free-proxy", "modelID": "public-light"},
            }
            req = urllib.request.Request(
                f"{BASE}/session/{sid}/message",
                data=json.dumps(payload).encode(),
                method="POST",
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=600) as r:
                r.read()
            lint_n = wait_done(sid)
            await page.goto(
                f"{BASE}/{DIR_ENC}/session/{sid}",
                wait_until="domcontentloaded",
                timeout=60000,
            )
            await page.wait_for_timeout(2500)
            shot = OUT / f"03_result_{slug}.png"
            await page.screenshot(path=str(shot), full_page=True)
            row = {
                "slug": slug,
                "session_id": sid,
                "lint_tool_calls": lint_n,
                "needed_manual_nudge": lint_n < 1,
                "seconds": round(time.time() - t0, 1),
                "screenshot": str(shot),
            }
            results.append(row)
            print("result", row)

        await browser.close()

    report = OUT / "web_ui_proof.json"
    report.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print("REPORT", report)
    skipped = [r for r in results if r["needed_manual_nudge"]]
    if skipped:
        print("PLAIN: lint was SKIPPED on:", [r["slug"] for r in skipped])
    else:
        print("PLAIN: all 3 runs called lint without manual nudge")


if __name__ == "__main__":
    asyncio.run(main())
