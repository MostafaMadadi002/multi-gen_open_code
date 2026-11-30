from pathlib import Path
p = Path(r"C:\Users\Mostafa_Madadi\.config\opencode\agents\marketer.md")
t = p.read_text(encoding="utf-8")
needle = "Before final gig/proposal text shown to the user: call `agent-data_lint_reply` (lang=fa or en). On FAIL, regenerate once and lint again."
repl = (
    "Before final gig/proposal text shown to the user: call `agent-data_lint_reply` (lang=fa or en). "
    "On FAIL, regenerate once and lint again. Final user-facing message must be ONLY the draft text "
    "(no Plan/Acceptance/tool names/`agent-data_*` / Done sections)."
)
if needle in t and "ONLY the draft text" not in t:
    t = t.replace(needle, repl, 1)
    p.write_text(t, encoding="utf-8")
    print("marketer.md tightened")
else:
    print("skip", "ONLY the draft text" in t)
