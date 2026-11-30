import { useCallback, useEffect, useMemo, useRef, useState, type MouseEvent } from "react";
import {
  ChatMessage,
  FileEntry,
  GoalReport,
  HistoryItem,
  approveGoal,
  createOpenCodeSession,
  deleteGoal,
  deleteSession,
  ChangeEntry,
  getChanges,
  getDiff,
  getGoal,
  getHealth,
  getHistory,
  getModels,
  getSessionMessages,
  listFiles,
  openLocal,
  readFile,
  sendSessionMessage,
  type ModelInfo,
} from "./api";

type Mode = "chat" | "ide";

const AGENT_DATA = "C:\\Users\\Mostafa_Madadi\\agent-data";
const AGENT_PROJECTS = "C:\\Users\\Mostafa_Madadi\\agent-projects";

function goalProjectDir(g: HistoryItem): string {
  if (g.project_dir) return g.project_dir;
  if (g.directory) return g.directory;
  const title = g.title || "";
  if (/snake/i.test(title)) return `${AGENT_PROJECTS}\\browser-snake-game-demo`;
  if (/2048|currency/i.test(title)) return `${AGENT_PROJECTS}\\currency-themed-2048`;
  if (/arz\s*bot|arz-bot/i.test(title)) return `${AGENT_PROJECTS}\\arz-bot-web-dashboard`;
  return AGENT_PROJECTS;
}

function titleFromText(text: string, fallback = "Chat"): string {
  const t = text.trim().replace(/\s+/g, " ");
  if (!t) return fallback;
  return t.length > 48 ? `${t.slice(0, 48)}…` : t;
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
  const [agentId, setAgentId] = useState("manager");
  const [modelId, setModelId] = useState("public-manager");
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [agents, setAgents] = useState<{ id: string; name: string }[]>([
    { id: "manager", name: "Manager" },
    { id: "coder", name: "Coder" },
    { id: "marketer", name: "Marketer" },
  ]);
  const [selectedGoalId, setSelectedGoalId] = useState<string | null>(null);
  const [goalReport, setGoalReport] = useState<GoalReport | null>(null);
  const [ideTab, setIdeTab] = useState<"files" | "changes">("changes");
  const [changes, setChanges] = useState<ChangeEntry[]>([]);
  const [diffText, setDiffText] = useState("");
  const [diffKind, setDiffKind] = useState("");
  const [vscodeLinked, setVscodeLinked] = useState<string | null>(null);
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

  const refreshChanges = useCallback(async (root: string) => {
    const data = await getChanges(root);
    setChanges(data.changes || data.files || []);
  }, []);

  const linkVsCode = useCallback(
    async (path: string, opts?: { line?: number; quiet?: boolean }) => {
      try {
        const res = await openLocal(path, "code", { line: opts?.line });
        setVscodeLinked(res.folder || path);
        return res;
      } catch (e) {
        if (!opts?.quiet) setError(String(e));
        throw e;
      }
    },
    []
  );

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
    getModels()
      .then((d) => {
        setModels(d.models || []);
        if (d.agents?.length) setAgents(d.agents);
      })
      .catch(() => {});
  }, [refreshHistory]);

  useEffect(() => {
    if (mode !== "ide") return;
    refreshFiles(cwd).catch((e) => setError(String(e)));
    refreshChanges(cwd).catch((e) => setError(String(e)));
  }, [mode, cwd, refreshFiles, refreshChanges]);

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


  const pendingContractGoal = useMemo(() => {
    return projects.find((g) => g.state === "WAITING_APPROVAL") || null;
  }, [projects]);

  const filteredSessions = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return sessions;
    return sessions.filter((s) => (s.title || "").toLowerCase().includes(q));
  }, [sessions, query]);

  const openSession = (s: HistoryItem) => {
    const dir = s.directory || activeProjectDir || AGENT_PROJECTS;
    setActiveProjectDir(dir);
    setSelectedGoalId(null);
    setGoalReport(null);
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

  const onSelectGoal = async (g: HistoryItem) => {
    const dir = goalProjectDir(g);
    setCwd(dir);
    setActiveProjectDir(dir);
    setActiveSessionId(null);
    setActiveTitle(g.title);
    setMessages([]);
    setSelectedGoalId(g.id);
    setMode("ide");
    setFilePath(null);
    setFileContent("");
    setGoalReport({
      id: g.id,
      title: g.title,
      state: g.state,
      project_dir: dir,
      key_files: g.key_files || [],
      run_hint: g.run_hint || `Open folder: ${dir}`,
      urls: g.urls || [],
      milestones_done: g.milestones_done,
      milestones_total: g.milestones_total,
    });
    try {
      const detail = await getGoal(g.id);
      const projectDir = detail.report?.project_dir || dir;
      if (detail.report) {
        setGoalReport(detail.report);
        setCwd(projectDir);
        setActiveProjectDir(projectDir);
      }
      setIdeTab("changes");
      await refreshFiles(projectDir);
      await refreshChanges(projectDir);
      await linkVsCode(projectDir, { quiet: true }).catch(() => {});
    } catch (e) {
      setError(String(e));
      refreshFiles(dir).catch(() => {});
    }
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

  const onApproveContract = async (goalId: string) => {
    if (!window.confirm(`Approve CONTRACT for\n${goalId}\nand start RUNNING?`)) return;
    setBusy(true);
    setError(null);
    try {
      const res = await approveGoal(goalId, { kind: "contract" });
      await refreshHistory();
      setMessages((m) => [
        ...m,
        {
          id: `local-approve-${Date.now()}`,
          role: "assistant",
          agent: "system",
          text: `CONTRACT تایید شد. state=${res.state || "RUNNING"}. manager می‌تواند coding را شروع کند.`,
        },
      ]);
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  };

  const goHome = () => {
    setMode("chat");
    setActiveSessionId(null);
    setActiveTitle("");
    setMessages([]);
    setDraft("");
    setError(null);
    setQuery("");
    setSelectedGoalId(null);
    setGoalReport(null);
    setActiveProjectDir(AGENT_PROJECTS);
    setCwd(AGENT_PROJECTS);
    setFilePath(null);
    setFileContent("");
    refreshHistory().catch(() => {});
  };

  const showChange = async (path: string, projectRoot?: string) => {
    setMode("ide");
    setIdeTab("changes");
    setFilePath(path);
    try {
      const d = await getDiff(path, projectRoot || cwd);
      setDiffKind(d.kind);
      setDiffText(d.diff || "");
      setFileContent(d.diff || "");
      await linkVsCode(path, { quiet: true }).catch(() => {});
    } catch (e) {
      setError(String(e));
    }
  };

  const openInIdeFile = async (path: string) => {
    setMode("ide");
    setIdeTab("files");
    try {
      const f = await readFile(path);
      setFilePath(f.path);
      setFileContent(f.binary ? "(binary)" : f.content);
      setDiffText("");
      setDiffKind("content");
      const parent = path.replace(/[\\/][^\\/]+$/, "");
      if (parent) {
        setCwd(parent.includes("agent-projects") ? cwd : parent);
      }
      await linkVsCode(path, { quiet: true }).catch(() => {});
    } catch (e) {
      setError(String(e));
    }
  };

  const onNewChat = () => {
    // Don't create an OpenCode session yet — first message becomes the sidebar title.
    setError(null);
    setActiveSessionId(null);
    setActiveTitle("");
    setMessages([]);
    setDraft("");
    setSelectedGoalId(null);
    setGoalReport(null);
    setMode("chat");
  };

  const isApprovePhrase = (text: string) => {
    const n = text.trim().toLowerCase();
    return n === "approved" || n === "approve" || n === "تایید" || n === "تاييد" || n === "تأیید";
  };

  const onSend = async () => {
    const text = draft.trim();
    if (!text || !activeSessionId || sending) return;
    if (isApprovePhrase(text) && pendingContractGoal) {
      setDraft("");
      await onApproveContract(pendingContractGoal.id);
      return;
    }
    setSending(true);
    setError(null);
    setDraft("");
    setMessages((m) => [
      ...m,
      { id: `local-${Date.now()}`, role: "user", text },
    ]);
    try {
      await sendSessionMessage(activeSessionId, text, { agent: agentId, modelId });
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

  const composer = (
    <div className="mx-auto w-full max-w-3xl px-4 pb-6">
      <div className="rounded-2xl border border-[var(--line)] bg-[var(--bg2)] shadow-[0_0_0_1px_rgba(255,255,255,0.02)]">
        <textarea
          className="min-h-[72px] w-full resize-none bg-transparent px-4 pt-4 text-sm outline-none placeholder:text-[var(--muted)]"
          placeholder="Ask anything, / for commands, @ for context..."
          disabled={sending}
          value={draft}
          dir="auto"
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              if (activeSessionId) onSend();
              else {
                const btn = (e.currentTarget.parentElement?.parentElement?.querySelector(
                  "button[title=\"Send\"]"
                ) as HTMLButtonElement | null);
                btn?.click();
              }
            }
          }}
        />
        <div className="flex items-center gap-2 border-t border-[var(--line)] px-3 py-2">
          <select
            className="rounded-md border border-[var(--line)] bg-[var(--bg)] px-2 py-1 text-xs"
            value={agentId}
            onChange={(e) => setAgentId(e.target.value)}
            title="Agent"
          >
            {agents.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name}
              </option>
            ))}
          </select>
          <select
            className="max-w-[220px] truncate rounded-md border border-[var(--line)] bg-[var(--bg)] px-2 py-1 text-xs"
            value={modelId}
            onChange={(e) => setModelId(e.target.value)}
            title="Model"
          >
            {models.map((m) => (
              <option key={m.id} value={m.id}>
                {m.id.startsWith("gemini") ? m.id : `${m.id} (${m.upstream_model || m.name})`}
              </option>
            ))}
          </select>
          <div className="flex-1" />
          <button
            type="button"
            disabled={sending || !draft.trim()}
            onClick={async () => {
              if (!activeSessionId) {
                setBusy(true);
                try {
                  const text = draft.trim();
                  const title = titleFromText(text);
                  const ses = await createOpenCodeSession(activeProjectDir, title);
                  const id = ses.id || ses.data?.id;
                  await refreshHistory();
                  if (id) {
                    setActiveSessionId(id);
                    setActiveTitle(title);
                    setMessages([]);
                    setDraft("");
                    setSending(true);
                    await sendSessionMessage(id, text, { agent: agentId, modelId });
                    await loadMessages(id);
                    await refreshHistory();
                  }
                } catch (e) {
                  setError(String(e));
                } finally {
                  setSending(false);
                  setBusy(false);
                }
                return;
              }
              onSend();
            }}
            className="grid h-8 w-8 place-items-center rounded-full border border-[var(--line)] bg-[var(--bg3)] text-sm hover:bg-[var(--hover)] disabled:opacity-40"
            title="Send"
          >
            ↑
          </button>
        </div>
      </div>
    </div>
  );

  const chatPane = (
    <div className="relative flex min-h-0 flex-1 flex-col">
      {pendingContractGoal && (
        <div className="flex items-center justify-between gap-3 border-b border-[var(--line)] bg-[#1a1510] px-4 py-2 text-sm text-[#e9c46a]">
          <div className="min-w-0 truncate">
            Approve CONTRACT: <span className="text-[var(--text)]">{pendingContractGoal.title}</span>
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={() => onApproveContract(pendingContractGoal.id)}
            className="shrink-0 rounded-md border border-[#e9c46a]/40 bg-[#2a2218] px-3 py-1 text-xs hover:bg-[#3a2e20]"
          >
            Approve
          </button>
        </div>
      )}
      {!activeSessionId ? (
        <div className="relative flex min-h-0 flex-1 flex-col">
          {goalReport ? (
            <div className="panel-scroll flex-1 space-y-4 px-6 py-5" dir="auto">
              <div>
                <div className="text-xs uppercase tracking-wide text-[var(--muted)]">Project report</div>
                <h2 className="mt-1 text-xl font-semibold">{goalReport.title}</h2>
                <div className="mt-1 text-sm text-[var(--muted)]">
                  state: {goalReport.state || "—"} · milestones:{" "}
                  {goalReport.milestones_done ?? 0}/{goalReport.milestones_total ?? 0}
                </div>
              </div>

              <div className="rounded-lg border border-[var(--line)] bg-[var(--bg2)] p-3">
                <div className="text-xs text-[var(--muted)]">Project folder</div>
                <div className="mt-1 break-all font-mono text-xs">{goalReport.project_dir}</div>
                <div className="mt-3 flex flex-wrap gap-2">
                  <button
                    type="button"
                    className="rounded border border-[var(--line)] px-2 py-1 text-xs hover:bg-[var(--hover)]"
                    onClick={() =>
                      openLocal(goalReport.project_dir, "explorer").catch((e) => setError(String(e)))
                    }
                  >
                    Open folder
                  </button>
                  <button
                    type="button"
                    className="rounded border border-[var(--line)] px-2 py-1 text-xs hover:bg-[var(--hover)]"
                    onClick={() =>
                      openLocal(goalReport.project_dir, "code").catch((e) => setError(String(e)))
                    }
                  >
                    Open in VS Code
                  </button>
                  <button
                    type="button"
                    className="rounded border border-[var(--line)] px-2 py-1 text-xs hover:bg-[var(--hover)]"
                    onClick={() => {
                      setMode("ide");
                      setCwd(goalReport.project_dir);
                      refreshFiles(goalReport.project_dir).catch((e) => setError(String(e)));
                    }}
                  >
                    Show in IDE
                  </button>
                  <button
                    type="button"
                    className="rounded border border-[var(--line)] px-2 py-1 text-xs hover:bg-[var(--hover)]"
                    onClick={() => navigator.clipboard?.writeText(goalReport.project_dir)}
                  >
                    Copy path
                  </button>
                </div>
              </div>

              {goalReport.key_files && goalReport.key_files.length > 0 && (
                <div>
                  <div className="mb-2 text-xs text-[var(--muted)]">Key files</div>
                  <div className="space-y-1">
                    {goalReport.key_files.map((f) => (
                      <button
                        key={f.path}
                        type="button"
                        className="block w-full truncate rounded border border-[var(--line)] bg-[var(--bg2)] px-3 py-2 text-left font-mono text-[11px] hover:bg-[var(--hover)]"
                        onClick={() => openInIdeFile(f.path)}
                        title={f.path}
                      >
                        {f.name}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {goalReport.urls && goalReport.urls.length > 0 && (
                <div>
                  <div className="mb-2 text-xs text-[var(--muted)]">URLs (after uvicorn)</div>
                  <ul className="space-y-1 text-sm">
                    {goalReport.urls.map((u) => (
                      <li key={u}>
                        <a className="text-[#7db7ff] hover:underline" href={u} target="_blank" rel="noreferrer">
                          {u}
                        </a>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              <div>
                <div className="mb-2 text-xs text-[var(--muted)]">How to run</div>
                <pre className="overflow-auto rounded-lg border border-[var(--line)] bg-[var(--bg2)] p-3 text-[11px] text-[#cfcfcf]">
                  {goalReport.run_hint}
                </pre>
              </div>

              {goalReport.milestones && goalReport.milestones.length > 0 && (
                <div>
                  <div className="mb-2 text-xs text-[var(--muted)]">Milestones</div>
                  <ul className="space-y-1 text-sm">
                    {goalReport.milestones.map((m) => (
                      <li key={m.index} className="flex items-center gap-2">
                        <span>{m.done ? "✓" : "○"}</span>
                        <span>{m.title}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          ) : (
            <>
              <div className="pointer-events-none absolute inset-0 grid place-items-center">
                <div className="select-none text-center">
                  <div className="text-5xl font-semibold tracking-tight text-[#222]">agent shell</div>
                  <div className="mt-3 text-sm text-[var(--muted)]">
                    یک پروژه از سایدبار انتخاب کن تا مسیر فایل‌ها و گزارش را ببینی
                  </div>
                </div>
              </div>
              <div className="flex-1" />
            </>
          )}
          {composer}
        </div>
      ) : (
        <>
          <div className="flex items-center justify-between border-b border-[var(--line)] px-4 py-2 text-sm">
            <div className="truncate">{activeTitle || activeSessionId}</div>
            <button
              type="button"
              className="text-xs text-[var(--muted)] hover:text-[var(--text)]"
              onClick={() => loadMessages(activeSessionId)}
            >
              Reload
            </button>
          </div>
          <div className="panel-scroll flex-1 space-y-3 px-4 py-4">
            {loadingMsgs && messages.length === 0 && (
              <div className="text-sm text-[var(--muted)]">Loading…</div>
            )}
            {messages.map((m, i) => {
              const isUser = m.role === "user";
              if (!m.text && !(m.tools && m.tools.length)) return null;
              return (
                <div
                  key={m.id || String(i)}
                  className={`mx-auto max-w-3xl rounded-lg px-3 py-2 text-sm leading-relaxed ${
                    isUser ? "bg-[var(--bg3)]" : "bg-[var(--bg2)]"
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
          {composer}
        </>
      )}
    </div>
  );


  return (
    <div className="flex h-full min-h-0 bg-[var(--bg)] text-[var(--text)]" dir="ltr">
      <aside className="flex w-[240px] shrink-0 flex-col border-r border-[var(--line)] bg-[var(--bg)]">
        <div className="flex items-center gap-2 px-3 py-3">
          <button
            type="button"
            className="grid h-7 w-7 place-items-center rounded border border-[var(--line)] text-xs hover:bg-[var(--hover)]"
            title="Home"
            onClick={goHome}
          >
            ⊞
          </button>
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
                selectedGoalId === p.id ? "bg-[var(--bg3)]" : ""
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
              className={`rounded-full px-3 py-1 ${mode === "ide" ? "bg-[var(--bg3)]" : "text-[var(--muted)]"}`}
              onClick={() => {
                const root = cwd || activeProjectDir || AGENT_PROJECTS;
                setMode("ide");
                setIdeTab("changes");
                refreshFiles(root).catch((e) => setError(String(e)));
                refreshChanges(root).catch((e) => setError(String(e)));
                linkVsCode(root, { quiet: true }).catch(() => {});
              }}
            >
              IDE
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
            <section className="flex w-[52%] min-w-[300px] flex-col border-r border-[var(--line)]">
              <div className="flex items-center gap-2 border-b border-[var(--line)] px-2 py-2">
                <button
                  type="button"
                  className="rounded border border-[var(--line)] px-2 py-1 text-xs text-[var(--muted)] hover:bg-[var(--hover)]"
                  onClick={goUp}
                >
                  ↑
                </button>
                <div className="min-w-0 flex-1 truncate font-mono text-[11px] text-[var(--muted)]" title={cwd}>
                  {cwd}
                </div>
                <button
                  type="button"
                  className="rounded border border-[var(--line)] px-2 py-1 text-[10px] text-[var(--muted)] hover:bg-[var(--hover)]"
                  onClick={() => openLocal(cwd, "explorer").catch((e) => setError(String(e)))}
                >
                  Folder
                </button>
                <button
                  type="button"
                  className={`rounded border px-2 py-1 text-[10px] hover:bg-[var(--hover)] ${
                    vscodeLinked === cwd
                      ? "border-[#3d7a4a] text-[#8fd19a]"
                      : "border-[var(--line)] text-[var(--muted)]"
                  }`}
                  onClick={() =>
                    linkVsCode(filePath || cwd)
                      .then(() => refreshChanges(cwd).catch(() => {}))
                      .catch(() => {})
                  }
                >
                  {vscodeLinked === cwd || (filePath && vscodeLinked) ? "VS Code linked" : "Connect VS Code"}
                </button>
              </div>
              <div className="flex items-center gap-1 border-b border-[var(--line)] px-2 py-1 text-[11px]">
                <button
                  type="button"
                  className={`rounded px-2 py-1 ${ideTab === "changes" ? "bg-[var(--bg3)]" : "text-[var(--muted)]"}`}
                  onClick={() => {
                    setIdeTab("changes");
                    refreshChanges(cwd).catch((e) => setError(String(e)));
                  }}
                >
                  Changes
                </button>
                <button
                  type="button"
                  className={`rounded px-2 py-1 ${ideTab === "files" ? "bg-[var(--bg3)]" : "text-[var(--muted)]"}`}
                  onClick={() => setIdeTab("files")}
                >
                  Files
                </button>
                <button
                  type="button"
                  className="ml-auto text-[10px] text-[var(--muted)] hover:text-[var(--text)]"
                  onClick={() => {
                    refreshFiles(cwd).catch(() => {});
                    refreshChanges(cwd).catch(() => {});
                  }}
                >
                  Refresh
                </button>
              </div>
              <div className="flex min-h-0 flex-1">
                <div className="w-52 shrink-0 overflow-auto border-r border-[var(--line)]">
                  {ideTab === "files" ? (
                    <>
                      {entries.length === 0 && (
                        <div className="px-2 py-3 text-[11px] text-[var(--muted)]">
                          Empty. Pick a project from the sidebar.
                        </div>
                      )}
                      {entries.map((en) => (
                        <button
                          key={en.path}
                          type="button"
                          className={`block w-full truncate px-2 py-1.5 text-left font-mono text-[11px] hover:bg-[var(--hover)] ${
                            filePath === en.path ? "bg-[var(--bg3)]" : ""
                          }`}
                          onClick={() => {
                            if (en.type === "dir") {
                              openFile(en).catch((e) => setError(String(e)));
                            } else {
                              openInIdeFile(en.path).catch((e) => setError(String(e)));
                            }
                          }}
                        >
                          {en.type === "dir" ? "📁 " : "📄 "}
                          {en.name}
                        </button>
                      ))}
                    </>
                  ) : (
                    <>
                      {changes.length === 0 && (
                        <div className="px-2 py-3 text-[11px] text-[var(--muted)]">
                          No changes yet. Agent edits will show here; click Connect VS Code to open the folder.
                        </div>
                      )}
                      {changes.map((ch) => (
                        <button
                          key={ch.path}
                          type="button"
                          className={`block w-full truncate px-2 py-1.5 text-left font-mono text-[11px] hover:bg-[var(--hover)] ${
                            filePath === ch.path ? "bg-[var(--bg3)]" : ""
                          }`}
                          title={ch.path}
                          onClick={() => showChange(ch.path, cwd).catch((e) => setError(String(e)))}
                        >
                          <span className="mr-1 text-[10px] text-[#e9c46a]">{ch.status || "•"}</span>
                          {ch.rel || ch.name}
                        </button>
                      ))}
                    </>
                  )}
                </div>
                <div className="flex min-w-0 flex-1 flex-col">
                  <div className="flex items-center gap-2 border-b border-[var(--line)] px-2 py-1 text-[10px] text-[var(--muted)]">
                    <span className="truncate">{filePath || "select a file"}</span>
                    {diffKind && <span className="shrink-0 rounded border border-[var(--line)] px-1">{diffKind}</span>}
                    {filePath && (
                      <button
                        type="button"
                        className="ml-auto shrink-0 rounded border border-[var(--line)] px-2 py-0.5 hover:bg-[var(--hover)]"
                        onClick={() => linkVsCode(filePath).catch(() => {})}
                      >
                        Open in VS Code
                      </button>
                    )}
                  </div>
                  <pre
                    className={`code-scroll flex-1 whitespace-pre-wrap p-3 text-[12px] ${
                      diffKind === "git" || diffKind === "untracked" ? "text-[#cfcfcf]" : "text-[#cfcfcf]"
                    }`}
                  >
                    {fileContent ||
                      "// Changes: click a file to preview diff\n// Connect VS Code opens the same folder and jumps to the file"}
                  </pre>
                </div>
              </div>
            </section>
            <section className="min-w-0 flex-1">{chatPane}</section>
          </div>
        )}
      </main>
    </div>
  );
}
