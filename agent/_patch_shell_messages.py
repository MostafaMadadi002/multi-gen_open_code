from pathlib import Path

p = Path("agent/shell_server.py")
t = p.read_text(encoding="utf-8")

# Sort sessions + raise limit
old = """        for s in items[:40]:
            if not isinstance(s, dict):
                continue
            sid = s.get("id") or ""
            title = s.get("title") or sid
            t = s.get("time") or {}
            sessions.append(
                {
                    "id": sid,
                    "title": title,
                    "updated_at": t.get("updated") or t.get("created"),
                    "directory": s.get("directory") or "",
                    "kind": "session",
                }
            )
"""
new = """        parsed: list[dict[str, Any]] = []
        for s in items:
            if not isinstance(s, dict):
                continue
            sid = s.get("id") or ""
            if not sid:
                continue
            tm = s.get("time") or {}
            parsed.append(
                {
                    "id": sid,
                    "title": s.get("title") or sid,
                    "updated_at": tm.get("updated") or tm.get("created") or 0,
                    "directory": s.get("directory") or "",
                    "kind": "session",
                    "agent": s.get("agent") or "",
                }
            )
        parsed.sort(key=lambda x: int(x.get("updated_at") or 0), reverse=True)
        sessions = parsed[:200]
"""
if "parsed: list[dict[str, Any]] = []" not in t:
    if old not in t:
        raise SystemExit("session loop not found")
    t = t.replace(old, new, 1)
    print("history sessions sorted")
else:
    print("history already sorted")

routes = '''

@app.get("/api/sessions/{session_id}/messages")
def session_messages(session_id: str) -> dict[str, Any]:
    """Fast local proxy: OpenCode message history for native shell chat."""
    sid = (session_id or "").strip()
    if not sid.startswith("ses_"):
        raise HTTPException(400, "invalid session_id")
    try:
        r = httpx.get(f"{OPENCODE}/session/{sid}/message", timeout=20.0)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"opencode unreachable: {exc}") from exc
    if r.status_code >= 400:
        raise HTTPException(r.status_code, r.text[:500] or "opencode messages failed")
    raw = r.json()
    items = raw if isinstance(raw, list) else list((raw or {}).get("data") or [])
    out: list[dict[str, Any]] = []
    for m in items:
        if not isinstance(m, dict):
            continue
        info = m.get("info") or {}
        role = info.get("role") or m.get("role") or ""
        agent = info.get("agent") or ""
        texts: list[str] = []
        tools: list[dict[str, Any]] = []
        for part in m.get("parts") or []:
            if not isinstance(part, dict):
                continue
            ptype = part.get("type")
            if ptype == "text" and part.get("text"):
                texts.append(str(part.get("text") or ""))
            elif ptype == "tool":
                st = part.get("state") or {}
                tools.append(
                    {
                        "tool": part.get("tool") or "",
                        "status": st.get("status") or "",
                    }
                )
        out.append(
            {
                "id": info.get("id") or m.get("id") or "",
                "role": role,
                "agent": agent,
                "text": "\\n\\n".join(texts).strip(),
                "tools": tools,
                "time": (info.get("time") or {}).get("created")
                or (info.get("time") or {}).get("completed"),
            }
        )
    return {"session_id": sid, "messages": out, "count": len(out)}


@app.post("/api/sessions/{session_id}/message")
async def session_send(session_id: str, request: Request) -> dict[str, Any]:
    """Proxy chat send to OpenCode POST /session/{id}/message (parts[])."""
    from fastapi import Request as _R  # keep import local if missing top

    sid = (session_id or "").strip()
    if not sid.startswith("ses_"):
        raise HTTPException(400, "invalid session_id")
    try:
        body = await request.json()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"invalid json: {exc}") from exc
    if not isinstance(body, dict):
        raise HTTPException(400, "expected object")
    text = str(body.get("text") or "").strip()
    parts = body.get("parts")
    if not parts:
        if not text:
            raise HTTPException(400, "text required")
        parts = [{"type": "text", "text": text}]
    payload = {
        "parts": parts,
        "agent": body.get("agent") or "manager",
        "model": body.get("model")
        or {"providerID": "free-proxy", "modelID": "public-manager"},
    }
    try:
        r = httpx.post(
            f"{OPENCODE}/session/{sid}/message",
            json=payload,
            timeout=600.0,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"opencode unreachable: {exc}") from exc
    if r.status_code >= 400:
        raise HTTPException(r.status_code, r.text[:800] or "opencode send failed")
    try:
        data = r.json()
    except Exception:  # noqa: BLE001
        data = {"raw": r.text[:500]}
    return {"ok": True, "session_id": sid, "result": data}


'''

# Fix the routes - Request must be imported at top, and don't use broken local import
routes = '''

@app.get("/api/sessions/{session_id}/messages")
def session_messages(session_id: str) -> dict[str, Any]:
    """Fast local proxy: OpenCode message history for native shell chat."""
    sid = (session_id or "").strip()
    if not sid.startswith("ses_"):
        raise HTTPException(400, "invalid session_id")
    try:
        r = httpx.get(f"{OPENCODE}/session/{sid}/message", timeout=20.0)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"opencode unreachable: {exc}") from exc
    if r.status_code >= 400:
        raise HTTPException(r.status_code, r.text[:500] or "opencode messages failed")
    raw = r.json()
    items = raw if isinstance(raw, list) else list((raw or {}).get("data") or [])
    out: list[dict[str, Any]] = []
    for m in items:
        if not isinstance(m, dict):
            continue
        info = m.get("info") or {}
        role = info.get("role") or m.get("role") or ""
        agent = info.get("agent") or ""
        texts: list[str] = []
        tools: list[dict[str, Any]] = []
        for part in m.get("parts") or []:
            if not isinstance(part, dict):
                continue
            ptype = part.get("type")
            if ptype == "text" and part.get("text"):
                texts.append(str(part.get("text") or ""))
            elif ptype == "tool":
                st = part.get("state") or {}
                tools.append(
                    {
                        "tool": part.get("tool") or "",
                        "status": st.get("status") or "",
                    }
                )
        out.append(
            {
                "id": info.get("id") or m.get("id") or "",
                "role": role,
                "agent": agent,
                "text": "\\n\\n".join(texts).strip(),
                "tools": tools,
                "time": (info.get("time") or {}).get("created")
                or (info.get("time") or {}).get("completed"),
            }
        )
    return {"session_id": sid, "messages": out, "count": len(out)}


@app.post("/api/sessions/{session_id}/message")
async def session_send(session_id: str, request: Request) -> Any:
    """Proxy chat send to OpenCode POST /session/{id}/message (parts[])."""
    sid = (session_id or "").strip()
    if not sid.startswith("ses_"):
        raise HTTPException(400, "invalid session_id")
    try:
        body = await request.json()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"invalid json: {exc}") from exc
    if not isinstance(body, dict):
        raise HTTPException(400, "expected object")
    text = str(body.get("text") or "").strip()
    parts = body.get("parts")
    if not parts:
        if not text:
            raise HTTPException(400, "text required")
        parts = [{"type": "text", "text": text}]
    payload = {
        "parts": parts,
        "agent": body.get("agent") or "manager",
        "model": body.get("model")
        or {"providerID": "free-proxy", "modelID": "public-manager"},
    }
    try:
        r = httpx.post(
            f"{OPENCODE}/session/{sid}/message",
            json=payload,
            timeout=600.0,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"opencode unreachable: {exc}") from exc
    if r.status_code >= 400:
        raise HTTPException(r.status_code, r.text[:800] or "opencode send failed")
    try:
        data = r.json()
    except Exception:  # noqa: BLE001
        data = {"raw": r.text[:500]}
    return {"ok": True, "session_id": sid, "result": data}


'''

if "/api/sessions/{session_id}/messages" not in t:
    # ensure Request import
    if "from fastapi import FastAPI, HTTPException, Query" in t and "Request" not in t.split("from fastapi import")[1].split("\n")[0]:
        t = t.replace(
            "from fastapi import FastAPI, HTTPException, Query",
            "from fastapi import FastAPI, HTTPException, Query, Request",
            1,
        )
    needle = '@app.get("/api/files")\n'
    if needle not in t:
        raise SystemExit("files route missing")
    t = t.replace(needle, routes + needle, 1)
    print("message routes added")
else:
    print("message routes already present")

p.write_text(t, encoding="utf-8")
print("shell_server written", p.stat().st_size)
