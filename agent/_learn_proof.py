"""Prove /learn Style notes change subsequent drafts (labelled TEST)."""

from __future__ import annotations

from pathlib import Path

from agent.data_paths import profile_path, profile_pending_path
from agent.mcp_store import memory_propose_update, save_proposal
from agent.profile_apply import apply_pending

SENT_1 = """TEST edited proposal #1 (not really sent):
Your Telegram bot support listing needs someone who can debug an existing bot, not rebuild it. I work in Python on bots that collect and post market data. I reproduce the failure, check data and logs, then send a small patch you can retest.

Plan: reproduce (1-2 days), patch with a check (2-4 days), runbook (1 day). Assumption: you can share hosting. Which library is production on? Is week one bugs only?
"""

SENT_2 = """TEST edited proposal #2 (not really sent):
Support for an existing Telegram bot is the job — Python, Bot API, databases, debugging. Short and concrete. No excitement openers. Milestones in days. Two sharp questions.

Reproduce (1-2 days), fix+check (2-4 days), runbook (1 day). Risk: unknown framework. Questions: production library/version? First-week scope bugs vs features?
"""


def main() -> None:
    Path(r"C:\Users\Mostafa_Madadi\agent-data\outputs\proposals\_test_sent_learn1.txt").write_text(
        SENT_1, encoding="utf-8"
    )
    Path(r"C:\Users\Mostafa_Madadi\agent-data\outputs\proposals\_test_sent_learn2.txt").write_text(
        SENT_2, encoding="utf-8"
    )

    memory_propose_update(
        """## Style

- TEST learn #1: Open with the client need (support on an existing Telegram bot); do not open with biography.
- TEST learn #1: Prefer reproduce then patch then runbook; keep under ~120 words when the listing is short.
- TEST learn #1: Cut restated stack lists when the job is bot-only.
"""
    )
    memory_propose_update(
        """## Style

- TEST learn #2: Put the assumption in one short line after the plan.
- TEST learn #2: Avoid naming specific past bots; use kinds of work only.
- TEST learn #2: Two sharp questions; no generic excitement openers.
"""
    )
    print(apply_pending(yes=True))

    # Restore section-5 profile proposals (user applies later)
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

    text = profile_path().read_text(encoding="utf-8")
    i = text.find("## Style")
    print("--- STYLE IN PROFILE ---")
    print(text[i : i + 900] if i >= 0 else "MISSING")

    styled = """# Proposal — Telegram bot support (TEST after Style apply)

## Job
PUBLIC TEST after /learn Style apply.

## Fit
- Score: 8/10
- Recommendation: apply with caution

## Proposal

Your listing is technical support on an existing Telegram bot — Python, Bot API, databases, debugging, and help testing changes. I build Telegram bots that collect and post market data, and I debug by reproducing the failure, checking logs and data, then shipping a small patch you can retest.

Plan:
1. Reproduce one reported issue (1–2 days).
2. Patch and add a short retest check (2–4 days).
3. Leave a short runbook (1 day).

Assumption: you can share how the bot is hosted and deployed today.

Which library and Python version is production on today? Is week one bugs only, or small features too?

## Client questions
1. Which library and Python version is production on today?
2. Is week one bugs only, or small features too?

## Facts to confirm
- Intern title / 3 years line / NDA / rate / availability after profile apply
- Framework names until confirmed from their stack
"""
    path = save_proposal(styled, "test-after-style-learn")
    print("styled draft:", path)
    print("pending:", profile_pending_path())


if __name__ == "__main__":
    main()
