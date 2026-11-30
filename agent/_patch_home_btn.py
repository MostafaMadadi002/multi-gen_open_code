from pathlib import Path
p = Path("web/src/App.tsx")
t = p.read_text(encoding="utf-8")

if "const goHome" not in t:
    needle = "  const onNewChat = async () => {"
    insert = '''  const goHome = () => {
    setMode("chat");
    setActiveSessionId(null);
    setActiveTitle("");
    setMessages([]);
    setDraft("");
    setError(null);
    setQuery("");
    setActiveProjectDir(AGENT_DATA);
    setCwd(AGENT_PROJECTS);
    setFilePath(null);
    setFileContent("");
    refreshHistory().catch(() => {});
  };

'''
    if needle not in t:
        raise SystemExit("onNewChat missing")
    t = t.replace(needle, insert + needle, 1)
    print("goHome added")

old = '''          <div className="grid h-7 w-7 place-items-center rounded border border-[var(--line)] text-xs">⊞</div>'''
new = '''          <button
            type="button"
            className="grid h-7 w-7 place-items-center rounded border border-[var(--line)] text-xs hover:bg-[var(--hover)]"
            title="Home"
            onClick={goHome}
          >
            ⊞
          </button>'''
if 'title="Home"' not in t:
    if old not in t:
        raise SystemExit("icon div missing")
    t = t.replace(old, new, 1)
    print("home button wired")
else:
    print("home already")

# Better home empty state
old_empty = '''        {!activeSessionId && (
          <div className="grid h-full place-items-center text-sm text-[var(--muted)]">
            چت را از سایدبار انتخاب کن — تاریخچه همین‌جا و سریع لود می‌شود
          </div>
        )}'''
new_empty = '''        {!activeSessionId && (
          <div className="flex h-full flex-col items-center justify-center gap-3 text-center">
            <div className="text-4xl font-semibold tracking-tight text-[#2a2a2a]">home</div>
            <div className="text-lg text-[var(--text)]">صفحه خانه</div>
            <div className="max-w-sm text-sm text-[var(--muted)]">
              یک چت از سایدبار انتخاب کن، یا session جدید بساز.
            </div>
            <button
              type="button"
              disabled={busy}
              onClick={onNewChat}
              className="mt-1 rounded-md border border-[var(--line)] bg-[var(--bg2)] px-4 py-2 text-sm hover:bg-[var(--hover)]"
            >
              + New session
            </button>
          </div>
        )}'''
if "صفحه خانه" not in t:
    if old_empty not in t:
        raise SystemExit("empty state missing")
    t = t.replace(old_empty, new_empty, 1)
    print("home empty state")
else:
    print("empty already")

p.write_text(t, encoding="utf-8")
print("ok")
