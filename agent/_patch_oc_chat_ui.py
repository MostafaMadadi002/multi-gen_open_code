from pathlib import Path
p = Path("web/src/App.tsx")
t = p.read_text(encoding="utf-8")

# imports
if "getModels" not in t:
    t = t.replace(
        "  getHistory,\n  getSessionMessages,\n",
        "  getHistory,\n  getModels,\n  getSessionMessages,\n",
        1,
    )
    t = t.replace(
        "  sendSessionMessage,\n} from \"./api\";",
        "  sendSessionMessage,\n  type ModelInfo,\n} from \"./api\";",
        1,
    )

# state
if "const [agentId" not in t:
    t = t.replace(
        "  const [busy, setBusy] = useState(false);",
        '''  const [busy, setBusy] = useState(false);
  const [agentId, setAgentId] = useState("manager");
  const [modelId, setModelId] = useState("public-manager");
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [agents, setAgents] = useState<{ id: string; name: string }[]>([
    { id: "manager", name: "Manager" },
    { id: "coder", name: "Coder" },
    { id: "marketer", name: "Marketer" },
  ]);''',
        1,
    )

# load models on mount
if "getModels()" not in t:
    t = t.replace(
        """  useEffect(() => {
    getHealth().then(setHealth).catch((e) => setError(String(e)));
    refreshHistory().catch((e) => setError(String(e)));
  }, [refreshHistory]);""",
        """  useEffect(() => {
    getHealth().then(setHealth).catch((e) => setError(String(e)));
    refreshHistory().catch((e) => setError(String(e)));
    getModels()
      .then((d) => {
        setModels(d.models || []);
        if (d.agents?.length) setAgents(d.agents);
      })
      .catch(() => {});
  }, [refreshHistory]);""",
        1,
    )

# send with agent/model
t = t.replace(
    "await sendSessionMessage(activeSessionId, text);",
    "await sendSessionMessage(activeSessionId, text, { agent: agentId, modelId });",
)

# create session with title based on agent - optional leave

# Replace chatPane composer + home to OpenCode-like
# Find chatPane = ( ... );  — replace from const chatPane to before return (

start = t.find("  const chatPane = (")
end = t.find("\n  return (", start)
if start < 0 or end < 0:
    raise SystemExit(f"chatPane bounds {start} {end}")

chat_pane = r'''  const composer = (
    <div className="mx-auto w-full max-w-3xl px-4 pb-6">
      <div className="rounded-2xl border border-[var(--line)] bg-[var(--bg2)] shadow-[0_0_0_1px_rgba(255,255,255,0.02)]">
        <textarea
          className="min-h-[72px] w-full resize-none bg-transparent px-4 pt-4 text-sm outline-none placeholder:text-[var(--muted)]"
          placeholder="Ask anything, / for commands, @ for context..."
          disabled={sending || (!activeSessionId && mode === "chat")}
          value={draft}
          dir="auto"
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              if (!activeSessionId) {
                onNewChat().then(() => {});
                return;
              }
              onSend();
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
                  const ses = await createOpenCodeSession(activeProjectDir, draft.slice(0, 40) || "New session");
                  const id = ses.id || ses.data?.id;
                  await refreshHistory();
                  if (id) {
                    setActiveSessionId(id);
                    setActiveTitle(draft.slice(0, 40) || "New session");
                    setMessages([]);
                    const text = draft.trim();
                    setDraft("");
                    setSending(true);
                    await sendSessionMessage(id, text, { agent: agentId, modelId });
                    await loadMessages(id);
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
      {!activeSessionId ? (
        <div className="relative flex min-h-0 flex-1 flex-col">
          <div className="pointer-events-none absolute inset-0 grid place-items-center">
            <div className="select-none text-6xl font-semibold tracking-tight text-[#222]">opencode</div>
          </div>
          <div className="flex-1" />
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

'''

t = t[:start] + chat_pane + t[end:]
p.write_text(t, encoding="utf-8")
print("App.tsx chat restyled", p.stat().st_size)
