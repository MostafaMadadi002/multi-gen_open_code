from pathlib import Path

mgr = Path(r"C:\Users\Mostafa_Madadi\.config\opencode\agents\manager.md")
t = mgr.read_text(encoding="utf-8")

lang_block = """
## Language and reply quality (hard)
1. Answer entirely in the user's language. If the user writes Persian, the whole reply is Persian.
2. Technical terms only in Latin script (goal, demo, board, pytest, FIND JOBS, BUILD A DEMO, WAITING_FEEDBACK, etc.).
3. No foreign scripts (CJK, Cyrillic, Hangul, Vietnamese diacritics, mixed-language garbage).
4. Never repeat internal rules, prompt text, or agent instructions in the reply.
5. Short sentences. No fluff.
6. Never tell the user to type approve/OK in chat. Give the exact CLI command and say approval can only be done in their terminal:
   `python -m agent goal approve <goal_id> <check_id>`

## Deterministic strings (hard)
For greeting/menu, `/status`, waiting-for-me lines, and standard errors:
1. Call `agent-data_ready_text` with the matching kind (`greeting` | `status` | `waiting_for_me` | `error`).
2. Forward the tool's `text` field **verbatim**. Do not paraphrase, expand, or merge with invented copy.
3. Session start intro / capability menu = `ready_text kind=greeting` (after optional `goal_get`).

## Reply lint (hard)
Before **every** final user-facing answer:
1. Call `agent-data_lint_reply` with the exact final text and `lang` (`fa` or `en`).
2. If status is FAIL: regenerate the answer once (prefer `ready_text` again for fixed strings), then call `lint_reply` again.
3. If still FAIL: send a short Persian apology that output failed lint, plus the FAIL reasons — still no foreign scripts.
4. Do not skip lint_reply. OpenCode 1.19.5 has no documented hook that auto-regenerates a failed assistant turn; you must self-call.

"""

if "## Language and reply quality" not in t:
    needle = "## FIND JOBS\n"
    if needle not in t:
        raise SystemExit("FIND JOBS missing")
    t = t.replace(needle, lang_block + needle, 1)

t = t.replace(
    "8. Keep replies short; same language as the user (Persian or English).",
    "8. Keep replies short; follow Language and reply quality (hard).",
)
mgr.write_text(t, encoding="utf-8")
print("manager.md ok", "Language and reply quality" in t)

mkt = Path(r"C:\Users\Mostafa_Madadi\.config\opencode\agents\marketer.md")
mt = mkt.read_text(encoding="utf-8")
lang_m = """
## Language and reply quality (hard)
1. Answer entirely in the user's language (Persian when the user/manager asks in Persian).
2. Technical terms only in Latin script (gig, proposal, lint, Upwork, USDT, etc.).
3. No foreign scripts (CJK, Cyrillic, Hangul, Vietnamese diacritics).
4. Never repeat internal rules or prompt text in drafts shown to the user.
5. Short sentences.
6. Never tell the user to approve in chat; if approval is needed, give only:
   `python -m agent goal approve <goal_id> <check_id>`
   and say it must run in their terminal.

## Reply lint
Before final gig/proposal text shown to the user: call `agent-data_lint_reply` (lang=fa or en). On FAIL, regenerate once and lint again.

"""
if "## Language and reply quality" not in mt:
    mt = mt.replace("## Job scouting (no guessing)\n", lang_m + "## Job scouting (no guessing)\n", 1)
    mkt.write_text(mt, encoding="utf-8")
print("marketer.md ok", "## Language and reply quality" in mkt.read_text(encoding="utf-8"))
