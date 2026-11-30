from pathlib import Path

# --- api.ts ---
ap = Path("web/src/api.ts")
at = ap.read_text(encoding="utf-8")
if "getSessionMessages" not in at:
    at = at.rstrip() + """

export type ChatMessage = {
  id: string;
  role: string;
  agent?: string;
  text: string;
  tools?: { tool: string; status: string }[];
  time?: number;
};

export async function getSessionMessages(sessionId: string) {
  const r = await fetch(`${base}/api/sessions/${encodeURIComponent(sessionId)}/messages`);
  if (!r.ok) throw new Error(await r.text());
  return r.json() as Promise<{ session_id: string; messages: ChatMessage[]; count: number }>;
}

export async function sendSessionMessage(
  sessionId: string,
  text: string,
  opts?: { agent?: string; modelId?: string }
) {
  const r = await fetch(`${base}/api/sessions/${encodeURIComponent(sessionId)}/message`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      text,
      agent: opts?.agent || "manager",
      model: {
        providerID: "free-proxy",
        modelID: opts?.modelId || "public-manager",
      },
    }),
  });
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}
"""
    ap.write_text(at + "\n", encoding="utf-8")
    print("api.ts ok")
else:
    print("api.ts already")

# --- rewrite App.tsx chat panel ---
# Write full App.tsx for clarity
app = Path("web/src/App.tsx")
app.write_text(r'''import { useCallback, useEffect, useMemo, useRef, useState, type MouseEvent } from "react";
import {
  ChatMessage,
  FileEntry,
  HistoryItem,
  createOpenCodeSession,
  deleteGoal,
  deleteSession,
  getHealth,
  getHistory,
  getSessionMessages,
  listFiles,
  readFile,
  sendSessionMessage,
} from "./api";

type Mode = "chat" | "idle";

const AGENT_DATA = "C:\\Users\\Mostafa_Madadi\\agent-data";
const AGENT_PROJECTS = "C:\\Users\\Mostafa_Madadi\\agent-projects";

function goalProjectDir(title: string): string {
  if (/snake/i.test(title)) return `${AGENT_PROJECTS}\\browser-snake-game-demo`;
  if (/2048|currency/i.test(title)) return `${AGENT_PROJECTS}\\currency-themed-2048`;
  return AGENT_DATA;
}

export default function App() {
  const [mode, setMode] = useState<Mode>("chat");
  const [health, setHealth] = useState<{ proxy?: boolean; opencode?: boolean } | null>(null);
  const [projects, setProjects] = useState<HistoryItem[]>([]);
  const [sessions, setSessions] = useState<HistoryItem[]>([]);
  const [query, setQuery] = useState("");
  const [activeProjectDir, setActiveProjectDir] = useState(AGENT_DATA);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [activeTitle, setActiveTitle] = useState<string>("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [msgCache, setMsgCache] = useState<Record<string, ChatMessage[]>>({});
  const [draft, setDraft] = useState("");
  const [loadingMsgs, setLoadingMsgs] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [cwd, setCwd] = useState(AGENT_PROJECTS);
  const [entries, setEntries] = useState<FileEntry[]>([]);
  const [filePath, setFilePath] = useState<string | null>(null);
  const [fileContent, setFileContent] = useState("");
  const [busy, setBusy] = useState(false);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const loadGen = useRef(0);

  const refreshHistory = useCallback(async () => {
    const h = await getHistory();
    setProjects(h.projects || []);
    setSessions(h.sessions || []);
    if (h.opencode_error) setError(`OpenCode sessions: ${h.opencode_error}`);
  }, []);

  const refreshFiles = useCallback(async (root: string) => {
    const data = await listFiles(root);
    setCwd(data.root);
    setEntries(data.entries);
  }, []);

  const loadMessages = useCallback(async (sid: string, opts?: { soft?: boolean }) => {
    const gen = ++loadGen.current;
    if (!opts?.soft) setLoadingMsgs(true);
    try {
      const t0 = performance.now();
      const data = await getSessionMessages(sid);
      if (gen !== loadGen.current) return;
      const list = data.messages || [];
      setMessages(list);
      setMsgCache((c) => ({ ...c, [sid]: list }));
      if (!opts?.soft) {
        console.debug(`msgs ${sid} ${list.length} in ${Math.round(performance.now() - t0)}ms`);
      }
    } catch (e) {
      if (gen !== loadGen.current) return;
      setError(String(e));
    } finally {
      if (gen === loadGen.current && !opts?.soft) setLoadingMsgs(false);
    }
  }, []);

  useEffect(() => {
    getHealth().then(setHealth).catch((e) => setError(String(e)));
    refreshHistory().catch((e) => setError(String(e)));
  }, [refreshHistory]);

  useEffect(() => {
    if (mode !== "idle") return;
    refreshFiles(cwd).catch((e) => setError(String(e)));
  }, [mode, cwd, refreshFiles]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sending]);

  // Light poll while waiting for assistant reply
  useEffect(() => {
    if (!activeSessionId || !sending) return;
    const id = window.setInterval(() => {
      loadMessages(activeSessionId, { soft: true }).catch(() => {});
    }, 1200);
    return () => window.clearInterval(id);
  }, [activeSessionId, sending, loadMessages]);

  const filteredSessions = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return sessions;
    return sessions.filter((s) => (s.title || "").toLowerCase().includes(q));
  }, [sessions, query]);

  const openSession = (s: HistoryItem) => {
    const dir = s.directory || AGENT_DATA;
    setActiveProjectDir(dir);
    setActiveSessionId(s.id);
    setActiveTitle(s.title || s.id);
    setMode("chat");
    if (msgCache[s.id]) {
      setMessages(msgCache[s.id]);
      loadMessages(s.id, { soft: true }).catch(() => {});
    } else {
      setMessages([]);
      loadMessages(s.id).catch(() => {});
    }
  };

  const onSelectGoal = (g: HistoryItem) => {
    const dir = goalProjectDir(g.title);
    setCwd(dir);
    setActiveProjectDir(dir);
    setActiveSessionId(null);
    setActiveTitle(g.title);
    setMessages([]);
  };

  const onDeleteSession = async (s: HistoryItem, e: MouseEvent) => {
    e.stopPropagation();
    if (!window.confirm(`Delete chat "${s.title || s.id}"?`)) return;
    setBusy(true);
    try {
      await deleteSession(s.id);
      setMsgCache((c) => {
        const n = { ...c };
        delete n[s.id];
        return n;
      });
      if (activeSessionId === s.id) {
        setActiveSessionId(null);
        setMessages([]);
        setActiveTitle("");
      }
      await refreshHistory();
    } catch (err) {
      setError(String(err));
    } finally {
      setBusy(false);
    }
  };

  const onDeleteGoal = async (g: HistoryItem, e: MouseEvent) => {
    e.stopPropagation();
    if (!window.confirm(`Delete goal "${g.title || g.id}" from sidebar?`)) return;
    setBusy(true);
    try {
      await deleteGoal(g.id);
      await refreshHistory();
    } catch (err) {
      setError(String(err));
    } finally {
      setBusy(false);
    }
  };

  const onNewChat = async () => {
    setBusy(true);
    setError(null);
    try {
      const ses = await createOpenCodeSession(activeProjectDir, "New session");
      const id = ses.id || ses.data?.id;
      await refreshHistory();
      if (id) {
        openSession({
          id,
          title: "New session",
          kind: "session",
          directory: activeProjectDir,
        });
      }
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  };

  const onSend = async () => {
    const text = draft.trim();
    if (!text || !activeSessionId || sending) return;
    setSending(true);
    setError(null);
    setDraft("");
    setMessages((m) => [
      ...m,
      { id: `local-${Date.now()}`, role: "user", text },
    ]);
    try {
      await sendSessionMessage(activeSessionId, text);
      await loadMessages(activeSessionId, { soft: true });
    } catch (e) {
      setError(String(e));
    } finally {
      setSending(false);
      await loadMessages(activeSessionId, { soft: true });
      refreshHistory().catch(() => {});
    }
  };

  const openFile = async (entry: FileEntry) => {
    if (entry.type === "dir") {
      setCwd(entry.path);
      setFilePath(null);
      setFileContent("");
      return;
    }
    const f = await readFile(entry.path);
    setFilePath(f.path);
    setFileContent(f.binary ? "(binary)" : f.content);
  };

  const goUp = () => {
    const parts = cwd.replace(/[\\/]+$/, "").split(/[\\/]/);
    if (parts.length <= 1) return;
    parts.pop();
    setCwd(parts.join("\\"));
  };

  const chatPane = (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex items-center justify-between border-b border-[var(--line)] px-4 py-2 text-sm">
        <div className="truncate text-[var(--muted)]">
          {activeSessionId ? activeTitle || activeSessionId : "Select a chat from the left"}
        </div>
        {activeSessionId && (
          <button
            type="button"
            className="text-xs text-[var(--muted)] hover:text-[var(--text)]"
            onClick={() => loadMessages(activeSessionId)}
          >
            Reload
          </button>
        )}
      </div>

      <div className="panel-scroll flex-1 space-y-3 px-4 py-4">
        {!activeSessionId && (
          <div className="grid h-full place-items-center text-sm text-[var(--muted)]">
            چت را از سایدبار انتخاب کن — تاریخچه همین‌جا و سریع لود می‌شود
          </div>
        )}
        {activeSessionId && loadingMsgs && messages.length === 0 && (
          <div className="text-sm text-[var(--muted)]">Loading…</div>
        )}
        {messages.map((m, i) => {
          const isUser = m.role === "user";
          if (!m.text && !(m.tools && m.tools.length)) return null;
          return (
            <div
              key={m.id || String(i)}
              className={`max-w-[900px] rounded-lg px-3 py-2 text-sm leading-relaxed ${
                isUser ? "ml-auto bg-[var(--bg3)]" : "mr-auto bg-[var(--bg2)]"
              }`}
              dir="auto"
            >
              <div className="mb-1 text-[11px] uppercase tracking-wide text-[var(--muted)]">
                {isUser ? "you" : m.agent || "assistant"}
              </div>
              {m.tools && m.tools.length > 0 && (
                <div className="mb-2 flex flex-wrap gap-1">
                  {m.tools.map((t, j) => (
                    <span
                      key={j}
                      className="rounded border border-[var(--line)] px-1.5 py-0.5 text-[10px] text-[var(--muted)]"
                    >
                      {t.tool} {t.status}
                    </span>
                  ))}
                </div>
              )}
              {m.text && <div className="whitespace-pre-wrap">{m.text}</div>}
            </div>
          );
        })}
        {sending && <div className="text-xs text-[var(--muted)]">Waiting for reply…</div>}
        <div ref={bottomRef} />
      </div>

      <div className="border-t border-[var(--line)] p-3">
        <div className="flex gap-2">
          <textarea
            className="min-h-[44px] max-h-40 flex-1 resize-y rounded-md border border-[var(--line)] bg-[var(--bg2)] px-3 py-2 text-sm outline-none focus:border-[#555]"
            placeholder={activeSessionId ? "Message…" : "Select a chat first"}
            disabled={!activeSessionId || sending}
            value={draft}
            dir="auto"
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                onSend();
              }
            }}
          />
          <button
            type="button"
            disabled={!activeSessionId || sending || !draft.trim()}
            onClick={onSend}
            className="rounded-md border border-[var(--line)] bg-[var(--bg3)] px-4 text-sm hover:bg-[var(--hover)] disabled:opacity-40"
          >
            Send
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex h-full min-h-0 bg-[var(--bg)] text-[var(--text)]" dir="ltr">
      <aside className="flex w-[240px] shrink-0 flex-col border-r border-[var(--line)] bg-[var(--bg)]">
        <div className="flex items-center gap-2 px-3 py-3">
          <div className="grid h-7 w-7 place-items-center rounded border border-[var(--line)] text-xs">⊞</div>
          <button
            type="button"
            className="grid h-7 w-7 place-items-center rounded border border-[var(--line)] text-lg leading-none hover:bg-[var(--hover)]"
            title="New session"
            disabled={busy}
            onClick={onNewChat}
          >
            +
          </button>
        </div>

        <div className="px-3 pb-2 text-sm font-medium text-[var(--muted)]">Projects</div>
        <div className="panel-scroll flex-1 px-1">
          {projects.map((p) => (
            <div
              key={p.id}
              className={`mb-0.5 group flex w-full items-stretch rounded-md hover:bg-[var(--hover)] ${
                activeTitle === p.title ? "bg-[var(--bg3)]" : ""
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
                className="shrink-0 px-2 text-[var(--muted)] opacity-60 hover:text-[#e07a5f] hover:opacity-100"
              >
                ×
              </button>
            </div>
          ))}

          <div className="mt-4 px-3 pb-1 text-xs font-medium uppercase tracking-wide text-[var(--muted)]">
            Chats
          </div>
          {filteredSessions.length === 0 && (
            <div className="px-3 text-xs text-[var(--muted)]">No sessions yet</div>
          )}
          {filteredSessions.map((s) => (
            <div
              key={s.id}
              className={`mb-0.5 group flex w-full items-center rounded-md hover:bg-[var(--hover)] ${
                activeSessionId === s.id ? "bg-[var(--bg3)]" : ""
              }`}
            >
              <button
                type="button"
                onClick={() => openSession(s)}
                className="min-w-0 flex-1 truncate px-3 py-2 text-left text-sm"
              >
                {s.title || s.id}
              </button>
              <button
                type="button"
                title="Delete chat"
                disabled={busy}
                onClick={(e) => onDeleteSession(s, e)}
                className="shrink-0 px-2 py-2 text-[var(--muted)] opacity-60 hover:text-[#e07a5f] hover:opacity-100"
              >
                ×
              </button>
            </div>
          ))}
        </div>

        <div className="space-y-1 border-t border-[var(--line)] px-3 py-3 text-sm text-[var(--muted)]">
          <div>proxy {health?.proxy ? "UP" : "DOWN"}</div>
          <div>opencode {health?.opencode ? "UP" : "DOWN"}</div>
          <button type="button" className="hover:text-[var(--text)]" onClick={() => refreshHistory()}>
            Refresh
          </button>
        </div>
      </aside>

      <main className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center gap-3 border-b border-[var(--line)] px-4 py-2">
          <div className="relative mx-auto w-full max-w-xl">
            <input
              className="w-full rounded-full border border-[var(--line)] bg-[var(--bg2)] px-4 py-2 text-sm outline-none placeholder:text-[var(--muted)] focus:border-[#444]"
              placeholder="Search sessions"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
          <div className="flex shrink-0 rounded-full border border-[var(--line)] p-0.5 text-xs">
            <button
              type="button"
              className={`rounded-full px-3 py-1 ${mode === "chat" ? "bg-[var(--bg3)]" : "text-[var(--muted)]"}`}
              onClick={() => setMode("chat")}
            >
              Chat
            </button>
            <button
              type="button"
              className={`rounded-full px-3 py-1 ${mode === "idle" ? "bg-[var(--bg3)]" : "text-[var(--muted)]"}`}
              onClick={() => setMode("idle")}
            >
              IDLE
            </button>
          </div>
        </header>

        {error && (
          <div className="border-b border-[var(--line)] bg-[#1a1510] px-4 py-2 text-xs text-[#e9c46a]">
            {error}{" "}
            <button type="button" className="underline" onClick={() => setError(null)}>
              dismiss
            </button>
          </div>
        )}

        {mode === "chat" ? (
          chatPane
        ) : (
          <div className="flex min-h-0 flex-1">
            <section className="flex w-[46%] min-w-[260px] flex-col border-r border-[var(--line)]">
              <div className="flex items-center gap-2 border-b border-[var(--line)] px-2 py-2">
                <button
                  type="button"
                  className="rounded border border-[var(--line)] px-2 py-1 text-xs text-[var(--muted)] hover:bg-[var(--hover)]"
                  onClick={goUp}
                >
                  ↑
                </button>
                <div className="truncate font-mono text-[11px] text-[var(--muted)]" title={cwd}>
                  {cwd}
                </div>
              </div>
              <div className="flex min-h-0 flex-1">
                <div className="w-48 shrink-0 overflow-auto border-r border-[var(--line)]">
                  {entries.map((en) => (
                    <button
                      key={en.path}
                      type="button"
                      className={`block w-full truncate px-2 py-1.5 text-left font-mono text-[11px] hover:bg-[var(--hover)] ${
                        filePath === en.path ? "bg-[var(--bg3)]" : ""
                      }`}
                      onClick={() => openFile(en).catch((e) => setError(String(e)))}
                    >
                      {en.type === "dir" ? "📁 " : "📄 "}
                      {en.name}
                    </button>
                  ))}
                </div>
                <pre className="code-scroll flex-1 whitespace-pre-wrap p-3 text-[#cfcfcf]">
                  {fileContent || "// select a file"}
                </pre>
              </div>
            </section>
            <section className="min-w-0 flex-1">{chatPane}</section>
          </div>
        )}
      </main>
    </div>
  );
}
''', encoding="utf-8")
print("App.tsx written", app.stat().st_size)
