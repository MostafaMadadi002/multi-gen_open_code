"""One-shot income-step setup helpers (run then delete if desired)."""

from __future__ import annotations

import json
from pathlib import Path

from agent.data_paths import ensure_data_layout, job_filters_path
from agent.digest import _ensure_decisions
from agent.mcp_store import jobs_add, memory_propose_update, save_proposal


def main() -> None:
    ensure_data_layout()
    job_filters_path().write_text(
        json.dumps(
            {
                "include": [
                    "python",
                    "django",
                    "react",
                    "telegram bot",
                    "web scraping",
                    "automation",
                    "dashboard",
                    "REST API",
                ],
                "exclude": [
                    "on-site",
                    "onsite",
                    "senior",
                    "5+ years",
                    "5 years",
                    "iOS",
                    "Swift",
                    "WordPress",
                    "crypto trading",
                    "signals",
                    "gambling",
                    "adult",
                ],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    _ensure_decisions()

    # Profile proposals (section 5) — do not apply
    memory_propose_update(
        """Replace/clarify pending profile facts (Mostafa confirms before apply):

CONFIRMED candidates after apply:
- Title: Full-Stack Developer (Intern), internship ends in about 3 weeks
- 3 years of hands-on development (confirmed by me)
- I review and test AI-assisted code myself (confirmed by me)
- Projects from Rahbin and clients must NOT be named or linked in proposals (no permission)
- Goal: a portfolio of 3 own, clean sample projects

REMOVE from pending/profile noise: the earlier pending line "Currently working at Rahbin Group".
Do not keep "Currently working at Rahbin Group" as PENDING APPLY.
"""
    )
    print("filters+decisions+profile pending ok")


JOB_TEXT = (
    "[PUBLIC TEST JOB — paraphrased from a public listing; label as test]\n"
    "Freelance Python developer for technical support of an existing Telegram bot. "
    "Hourly, contractor, may need to sign an NDA, possible participation in testing changes. "
    "Requirements: at least intermediate Python, understanding of the Telegram Bot API, "
    "experience with databases, debugging skills, preferably a framework such as Flask, "
    "aiogram or Telebot."
)


def write_test_proposal() -> Path:
    """Authoritative test proposal following hard style rules (CONFIRMED-only)."""
    # Note: title/intern/3yr not yet CONFIRMED in profile.md apply — put under facts
    content = f"""# Proposal — Telegram bot technical support (PUBLIC TEST)

## Job
{JOB_TEXT}

## Fit
- **Score:** 8/10
- **Reasons:** Python + Telegram bots + debugging/databases match CONFIRMED skills; hourly support of an existing bot fits small contractor work.
- **Red flags:** NDA unsigned/unknown; preferred frameworks (Flask/aiogram/Telebot) not in CONFIRMED; title/rate/availability not applied to profile yet.
- **Recommendation:** apply with caution

## Proposal

Your need is technical support on an existing Telegram bot — intermediate Python, Bot API, databases, and debugging — with possible help testing changes. I build Telegram bots that collect and post market data, and I work with Python, Django, React, REST APIs, SQL, and Git. I debug production-style issues by reproducing them, checking logs and data, then shipping a small fix you can verify.

Plan:
1. Reproduce one reported issue or walk the main bot flow with your access notes (1–2 days).
2. Patch and add a short check so the same failure is easy to retest (2–4 days).
3. Leave a short runbook: how to restart, where logs live, what to watch after a change (1 day).

Assumption: you can share how the bot is hosted and how you deploy today.
I will not claim Flask, aiogram, or Telebot until we confirm what the bot actually uses.

## Client questions
1. Which library and Python version does the production bot use today (aiogram, Telebot, python-telegram-bot, or something else)?
2. For the first two weeks, is support mostly bugfixes and stability, or also small feature changes and test help?

## Facts to confirm
- Title line: Full-Stack Developer (Intern), internship ends in about 3 weeks (pending profile apply)
- Whether to state "3 years of hands-on development" on this application (pending apply)
- Willingness to sign an NDA
- Hourly rate and weekly hour cap
- Availability window (timezone GMT+4:30)
- Exact Telegram framework and any Flask usage in the current codebase
- Database engine in production
"""
    path = save_proposal(content, "test-telegram-bot-support")
    job = jobs_add(
        title="[TEST] Telegram bot technical support",
        status="drafted",
        fit_score=8,
        recommendation="apply with caution",
        proposal_path=str(path),
        source="public-test-paraphrase",
        notes="PUBLIC TEST JOB — paraphrased; do not send as-is without Mostafa edit",
    )
    print(path)
    print(job["id"])
    return path


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == "proposal":
        write_test_proposal()
    else:
        main()
