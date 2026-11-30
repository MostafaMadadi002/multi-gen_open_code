from pathlib import Path

# shell_server.py
p = Path("agent/shell_server.py")
t = p.read_text(encoding="utf-8")
block = '''

@app.delete("/api/goals/{goal_id}")
def goal_remove(goal_id: str) -> dict[str, Any]:
    """Delete a goal folder from the sidebar (agent-data/goals/<id>/)."""
    from agent.goals import goal_delete

    try:
        return goal_delete(goal_id)
    except FileNotFoundError as e:
        raise HTTPException(404, str(e)) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.delete("/api/sessions/{session_id}")
def session_remove(session_id: str) -> dict[str, Any]:
    """Proxy DELETE to OpenCode so chat proof/junk sessions can be removed from the sidebar."""
    sid = (session_id or "").strip()
    if not sid.startswith("ses_"):
        raise HTTPException(400, "invalid session_id")
    try:
        r = httpx.delete(f"{OPENCODE}/session/{sid}", timeout=20.0)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"opencode unreachable: {exc}") from exc
    if r.status_code >= 400:
        raise HTTPException(r.status_code, r.text[:500] or "opencode delete failed")
    body: Any
    try:
        body = r.json()
    except Exception:  # noqa: BLE001
        body = r.text
    return {"ok": True, "deleted": sid, "opencode": body}


'''
if '/api/sessions/{session_id}' not in t:
    needle = '@app.get("/api/files")\n'
    if needle not in t:
        raise SystemExit('files route missing')
    t = t.replace(needle, block + needle, 1)
    p.write_text(t, encoding='utf-8')
    print('shell_server patched')
else:
    print('shell_server already patched')

# api.ts
ap = Path("web/src/api.ts")
at = ap.read_text(encoding="utf-8")
if "export async function deleteSession" not in at:
    at = at.rstrip() + '''

export async function deleteSession(sessionId: string) {
  const r = await fetch(`${base}/api/sessions/${encodeURIComponent(sessionId)}`, {
    method: "DELETE",
  });
  if (!r.ok) throw new Error(await r.text());
  return r.json() as Promise<{ ok: boolean; deleted: string }>;
}

export async function deleteGoal(goalId: string) {
  const r = await fetch(`${base}/api/goals/${encodeURIComponent(goalId)}`, {
    method: "DELETE",
  });
  if (!r.ok) throw new Error(await r.text());
  return r.json() as Promise<{ ok: boolean; deleted: string }>;
}
'''
    ap.write_text(at + "\n", encoding="utf-8")
    print("api.ts patched")
else:
    print("api.ts already patched")
