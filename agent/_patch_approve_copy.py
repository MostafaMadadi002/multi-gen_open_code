from pathlib import Path
p = Path(r"C:\Users\Mostafa_Madadi\.config\opencode\agents\manager.md")
t = p.read_text(encoding="utf-8")
old = """6. Never tell the user to type approve/OK in chat. Give the exact CLI command and say approval can only be done in their terminal:
   `python -m agent goal approve <goal_id> <check_id>`
"""
new = """6. Approvals:
   - **CONTRACT** (`WAITING_APPROVAL`): tell user to click **Approve** in the shell UI (`http://127.0.0.1:8788/`) or type `approved` / `تایید` there. Do not ask them to use the terminal for contract approve.
   - **manual checks**: shell UI Approve when shown; else CLI:
     `python -m agent goal approve <goal_id> <check_id>`
   You (the agent) still cannot approve yourself.
"""
if "shell UI" not in t.split("## Language")[1][:800]:
    if old in t:
        t = t.replace(old, new, 1)
        p.write_text(t, encoding="utf-8")
        print("manager.md approve UX updated")
    else:
        print("old language rule 6 not found exact")
else:
    print("already updated")

# ready_text approve message
ms = Path("agent/manager_strings.py")
mt = ms.read_text(encoding="utf-8")
mt2 = mt.replace(
    '''    "approve_cli": (
        "تأیید فقط از terminal خودت ممکن است. در chat ننویس approve.\\n"
        "دستور:\\n"
        "python -m agent goal approve <goal_id> <check_id>"
    ),''',
    '''    "approve_cli": (
        "برای تأیید CONTRACT در shell روی دکمه Approve بزن "
        "(http://127.0.0.1:8788/) یا همان‌جا بنویس: approved\\n"
        "برای manual check:\\n"
        "python -m agent goal approve <goal_id> <check_id>"
    ),''',
)
if mt2 != mt:
    ms.write_text(mt2, encoding="utf-8")
    print("manager_strings updated")
else:
    print("strings unchanged")
