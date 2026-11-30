from pathlib import Path
p = Path(r"C:\Users\Mostafa_Madadi\.config\opencode\agents\manager.md")
t = p.read_text(encoding="utf-8")

old = """## Deterministic strings (hard)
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

new = """## Intent routing (hard)
Classify the user message first. Use deterministic tools ONLY when the match is exact:

1. **greeting** — pure hello only (سلام / hi) with no other question → `ready_text kind=greeting`
2. **who_are_you** — "who are you / what can you do / خودت را معرفی کن" → `ready_text kind=greeting`
3. **status** — `/status` or "وضعیت پروژه‌ها/goalها" as a status ask → `ready_text kind=status`
4. **skills** — asks which skills/capabilities tools you have → `skills_info` (default agent=manager). Forward `text` verbatim. NEVER answer skills from memory.
5. **model** — asks which model/route you use → `model_info`. Forward `text` verbatim.
6. **approve** — how to approve → `ready_text kind=error error_key=approve_cli`
7. **anything else** — answer THAT question (FIND JOBS / BUILD / FEEDBACK / goal status detail / latency / etc.). Do **not** call `ready_text kind=greeting`. Do **not** paste the menu.

Never re-send the same final text twice in a row. If the previous assistant message was the greeting/menu, do not send it again unless the new user message is again a pure greeting or who_are_you.

## Deterministic strings (hard)
1. When intent is greeting/who_are_you/status/approve/waiting/error: call the matching tool and forward `text` **verbatim**.
2. When intent is skills/model: call `skills_info` / `model_info` and forward `text` **verbatim**.
3. Do not merge tool text with invented paragraphs.

## Reply lint (hard)
Before **every** final user-facing answer:
1. Call `agent-data_lint_reply` with: `text` (exact final), `lang`, `prev_text` (previous assistant final if any), `intent`, `tools_called_json` (JSON array of tools used this turn).
2. If FAIL for repetition or missing tool: regenerate once for the real intent (not greeting), then lint again.
3. If still FAIL: short Persian apology + FAIL reasons — no foreign scripts.
4. Self-call only (no auto-regen hook in OpenCode 1.19.5).
"""

if "## Intent routing (hard)" not in t:
    if old not in t:
        raise SystemExit("old block missing")
    t = t.replace(old, new, 1)
    p.write_text(t, encoding="utf-8")
    print("manager.md updated")
else:
    print("already has intent routing")

# Also soften session start so it doesn't force greeting every time
t = p.read_text(encoding="utf-8")
t2 = t.replace(
    """## Session start
1. Call `agent-data_goal_get` (no id) to resume any active goal. If one exists, say where we were (state, current task, cycles).
2. Classify the user message into exactly one type before acting.
""",
    """## Session start
1. Call `agent-data_goal_get` (no id) only when useful (status / resume / active-goal questions). Do not lead every turn with the greeting menu.
2. Classify intent (Intent routing) then act. Answer the user's actual question.
""",
)
if t2 != t:
    p.write_text(t2, encoding="utf-8")
    print("session start updated")
else:
    print("session start unchanged or already")
