from pathlib import Path

# shell create session proxy
p = Path("agent/shell_server.py")
t = p.read_text(encoding="utf-8")
route = '''
@app.post("/api/sessions")
async def session_create(request: Request) -> dict[str, Any]:
    """Create OpenCode session via shell proxy (avoids browser CORS NetworkError to :4096)."""
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    if not isinstance(body, dict):
        body = {}
    payload = {
        "title": str(body.get("title") or "New session"),
    }
    directory = str(body.get("directory") or "").strip()
    if directory:
        payload["directory"] = directory
    try:
        r = httpx.post(f"{OPENCODE}/session", json=payload, timeout=30.0)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"opencode unreachable: {exc}") from exc
    if r.status_code >= 400 and directory:
        # retry without directory
        try:
            r = httpx.post(
                f"{OPENCODE}/session",
                json={"title": payload["title"]},
                timeout=30.0,
            )
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(502, f"opencode unreachable: {exc}") from exc
    if r.status_code >= 400:
        raise HTTPException(r.status_code, r.text[:500] or "create session failed")
    try:
        return r.json()
    except Exception:  # noqa: BLE001
        return {"ok": True, "raw": r.text[:200]}


'''
if '@app.post("/api/sessions")\n' not in t:
    t = t.replace('@app.delete("/api/sessions/{session_id}")\n', route + '@app.delete("/api/sessions/{session_id}")\n', 1)
    p.write_text(t, encoding="utf-8")
    print("create session route")
else:
    print("create exists")

# api.ts use shell proxy
ap = Path("web/src/api.ts")
at = ap.read_text(encoding="utf-8")
old = '''/** Create a new OpenCode session in a project directory (best-effort). */
export async function createOpenCodeSession(directory: string, title?: string) {
  const r = await fetch(`${OC}/session`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title: title || "New session", directory }),
  });
  if (!r.ok) {
    // fallback without directory
    const r2 = await fetch(`${OC}/session`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title: title || "New session" }),
    });
    if (!r2.ok) throw new Error(await r2.text());
    return r2.json();
  }
  return r.json();
}'''
new = '''/** Create a new OpenCode session via shell proxy (same-origin; no CORS to :4096). */
export async function createOpenCodeSession(directory: string, title?: string) {
  const r = await fetch(`${base}/api/sessions`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title: title || "New session", directory }),
  });
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}'''
if old in at:
    at = at.replace(old, new, 1)
    ap.write_text(at, encoding="utf-8")
    print("api create proxied")
elif "api/sessions" in at and "createOpenCodeSession" in at:
    print("api already proxied-ish")
else:
    # loose replace
    import re
    at2, n = re.subn(
        r"export async function createOpenCodeSession[\s\S]*?\n\}\n\nexport async function deleteSession",
        new + "\n\nexport async function deleteSession",
        at,
        count=1,
    )
    if n:
        ap.write_text(at2, encoding="utf-8")
        print("api create proxied via regex")
    else:
        print("FAILED api patch")
