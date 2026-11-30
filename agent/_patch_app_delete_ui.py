from pathlib import Path
p = Path("web/src/App.tsx")
t = p.read_text(encoding="utf-8")
if "onDeleteSession" in t:
    print("handlers already present")
else:
    handlers = '''
  const onDeleteSession = async (s: HistoryItem, e: React.MouseEvent) => {
    e.stopPropagation();
    const label = s.title || s.id;
    if (!window.confirm(`Delete chat "${label}"? This cannot be undone.`)) return;
    setBusy(true);
    setError(null);
    try {
      await deleteSession(s.id);
      if (activeSessionId === s.id) {
        setActiveSessionId(null);
        setIframeSrc(null);
      }
      await refreshHistory();
    } catch (err) {
      setError(String(err));
    } finally {
      setBusy(false);
    }
  };

  const onDeleteGoal = async (g: HistoryItem, e: React.MouseEvent) => {
    e.stopPropagation();
    const label = g.title || g.id;
    if (
      !window.confirm(
        `Delete project/goal "${label}" from the sidebar?\\nRemoves agent-data/goals/${g.id}/ (not the code folder in agent-projects).`
      )
    ) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await deleteGoal(g.id);
      await refreshHistory();
    } catch (err) {
      setError(String(err));
    } finally {
      setBusy(false);
    }
  };

'''
    needle = "  const onNewChat = async () => {"
    if needle not in t:
        raise SystemExit("onNewChat missing")
    t = t.replace(needle, handlers + needle, 1)
    p.write_text(t, encoding="utf-8")
    print("handlers added")

t = p.read_text(encoding="utf-8")
# Replace projects map buttons
old_proj = '''          {projects.map((p) => (
            <button
              key={p.id}
              type="button"
              onClick={() => onSelectGoal(p)}
              className={`mb-0.5 flex w-full flex-col rounded-md px-3 py-2 text-left text-sm hover:bg-[var(--hover)] ${
                activeProjectDir.includes(p.title.split("-").slice(-1)[0] || "___") ||
                (iframeSrc && goalProjectDir(p.title) === activeProjectDir)
                  ? "bg-[var(--bg3)]"
                  : ""
              }`}
            >
              <span className="truncate">{p.title}</span>
              <span className="truncate text-[11px] text-[var(--muted)]">
                {p.state} · {p.milestones_done}/{p.milestones_total}
              </span>
            </button>
          ))}'''

new_proj = '''          {projects.map((p) => (
            <div
              key={p.id}
              className={`mb-0.5 group flex w-full items-stretch rounded-md hover:bg-[var(--hover)] ${
                activeProjectDir.includes(p.title.split("-").slice(-1)[0] || "___") ||
                (iframeSrc && goalProjectDir(p.title) === activeProjectDir)
                  ? "bg-[var(--bg3)]"
                  : ""
              }`}
            >
              <button
                type="button"
                onClick={() => onSelectGoal(p)}
                className="flex min-w-0 flex-1 flex-col px-3 py-2 text-left text-sm"
              >
                <span className="truncate">{p.title}</span>
                <span className="truncate text-[11px] text-[var(--muted)]">
                  {p.state} · {p.milestones_done}/{p.milestones_total}
                </span>
              </button>
              <button
                type="button"
                title="Delete project"
                disabled={busy}
                onClick={(e) => onDeleteGoal(p, e)}
                className="shrink-0 px-2 text-[var(--muted)] opacity-60 hover:text-[#e07a5f] hover:opacity-100 group-hover:opacity-100"
              >
                ×
              </button>
            </div>
          ))}'''

if "onDeleteGoal(p, e)" not in t:
    if old_proj not in t:
        raise SystemExit("projects block not found exact")
    t = t.replace(old_proj, new_proj, 1)
    print("projects UI updated")
else:
    print("projects UI already")

old_ses = '''          {filteredSessions.map((s) => (
            <button
              key={s.id}
              type="button"
              onClick={() => onSelectSession(s)}
              className={`mb-0.5 w-full truncate rounded-md px-3 py-2 text-left text-sm hover:bg-[var(--hover)] ${
                activeSessionId === s.id ? "bg-[var(--bg3)]" : ""
              }`}
            >
              {s.title || s.id}
            </button>
          ))}'''

new_ses = '''          {filteredSessions.map((s) => (
            <div
              key={s.id}
              className={`mb-0.5 group flex w-full items-center rounded-md hover:bg-[var(--hover)] ${
                activeSessionId === s.id ? "bg-[var(--bg3)]" : ""
              }`}
            >
              <button
                type="button"
                onClick={() => onSelectSession(s)}
                className="min-w-0 flex-1 truncate px-3 py-2 text-left text-sm"
              >
                {s.title || s.id}
              </button>
              <button
                type="button"
                title="Delete chat"
                disabled={busy}
                onClick={(e) => onDeleteSession(s, e)}
                className="shrink-0 px-2 py-2 text-[var(--muted)] opacity-60 hover:text-[#e07a5f] hover:opacity-100 group-hover:opacity-100"
              >
                ×
              </button>
            </div>
          ))}'''

if "onDeleteSession(s, e)" not in t:
    if old_ses not in t:
        raise SystemExit("sessions block not found exact")
    t = t.replace(old_ses, new_ses, 1)
    print("sessions UI updated")
else:
    print("sessions UI already")

# React.MouseEvent needs no import if we use import type - in react 18 with jsx runtime, React namespace may need import
if "React.MouseEvent" in t and 'import { useCallback' in t and "import type" not in t and "import React" not in t:
    t = t.replace(
        'import { useCallback, useEffect, useMemo, useState } from "react";',
        'import { useCallback, useEffect, useMemo, useState, type MouseEvent } from "react";',
        1,
    )
    t = t.replace("React.MouseEvent", "MouseEvent")
    print("MouseEvent import fixed")

p.write_text(t, encoding="utf-8")
print("done App.tsx")
