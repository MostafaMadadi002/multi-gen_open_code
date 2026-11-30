from pathlib import Path

# api.ts
ap = Path("web/src/api.ts")
at = ap.read_text(encoding="utf-8")
if "export async function approveGoal" not in at:
    at = at.rstrip() + '''

export async function approveGoal(
  goalId: string,
  opts?: { kind?: "contract" | "manual"; check_id?: string; confirm_check_id?: string }
) {
  const r = await fetch(`${base}/api/goals/${encodeURIComponent(goalId)}/approve`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      kind: opts?.kind || "contract",
      check_id: opts?.check_id,
      confirm_check_id: opts?.confirm_check_id || opts?.check_id,
    }),
  });
  if (!r.ok) throw new Error(await r.text());
  return r.json() as Promise<{ ok: boolean; state?: string; kind: string }>;
}
'''
    ap.write_text(at + "\n", encoding="utf-8")
    print("api approveGoal")

# App.tsx — import + banner + intercept
p = Path("web/src/App.tsx")
t = p.read_text(encoding="utf-8")
if "approveGoal" not in t:
    t = t.replace(
        "  createOpenCodeSession,\n  deleteGoal,\n",
        "  approveGoal,\n  createOpenCodeSession,\n  deleteGoal,\n",
        1,
    )

# pending approve from projects
if "pendingContractGoal" not in t:
    # after filteredSessions useMemo, add derived pending
    needle = "  const filteredSessions = useMemo(() => {"
    # find end of that useMemo block - insert after filteredSessions
    idx = t.find(needle)
    if idx < 0:
        raise SystemExit("filteredSessions missing")
    # insert before filteredSessions a helper and after projects state usage
    helper = '''
  const pendingContractGoal = useMemo(() => {
    return projects.find((g) => g.state === "WAITING_APPROVAL") || null;
  }, [projects]);

'''
    t = t.replace(needle, helper + needle, 1)
    print("pendingContractGoal")

# approve handler
if "const onApproveContract" not in t:
    t = t.replace(
        "  const goHome = () => {",
        '''  const onApproveContract = async (goalId: string) => {
    if (!window.confirm(`Approve CONTRACT for\\n${goalId}\\nand start RUNNING?`)) return;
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

  const goHome = () => {''',
        1,
    )
    print("onApproveContract")

# banner in chatPane - after opening relative flex
old_chat = '''  const chatPane = (
    <div className="relative flex min-h-0 flex-1 flex-col">
      {!activeSessionId ? ('''
new_chat = '''  const chatPane = (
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
      {!activeSessionId ? ('''
if "Approve CONTRACT:" not in t:
    if old_chat not in t:
        raise SystemExit("chatPane start missing")
    t = t.replace(old_chat, new_chat, 1)
    print("banner added")

# Intercept approved / تایید / approve in send paths
# Patch onSend start
if "isApprovePhrase" not in t:
    t = t.replace(
        "  const onSend = async () => {\n    const text = draft.trim();\n    if (!text || !activeSessionId || sending) return;",
        '''  const isApprovePhrase = (text: string) => {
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
    }''',
        1,
    )
    print("intercept send")

p.write_text(t, encoding="utf-8")
print("App patched")
