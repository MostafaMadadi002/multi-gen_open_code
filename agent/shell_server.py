"""Local agent shell API (:8788) — history (goals + OpenCode sessions) + project files."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from agent.data_paths import agent_data_dir, ensure_data_layout
from agent.settings import load_config

app = FastAPI(title="agent-shell", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        "http://127.0.0.1:8878",
        "http://localhost:8878",
        "http://127.0.0.1:8788",
        "http://localhost:8788",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

OPENCODE = "http://127.0.0.1:4097"
PROXY = "http://127.0.0.1:8877"
ALLOWED_ROOTS = [
    Path.home() / "agent-data",
    Path.home() / "agent-projects",
    Path.home() / "Desktop" / "agent-projects",
    Path.home() / "Desktop" / "multi gen",
]


def _safe_path(raw: str) -> Path:
    p = Path(raw).expanduser().resolve()
    for root in ALLOWED_ROOTS:
        try:
            r = root.resolve()
            if str(p).lower().startswith(str(r).lower() + "\\") or p == r:
                return p
            if str(p).lower().startswith(str(r).lower() + "/"):
                return p
        except OSError:
            continue
    raise HTTPException(403, f"path not allowed: {p}")


def _projects_root() -> Path:
    home = Path.home()
    preferred = home / "agent-projects"
    if preferred.is_dir():
        return preferred
    desktop = home / "Desktop" / "agent-projects"
    if desktop.is_dir():
        return desktop
    return preferred


def _infer_project_dir(st: dict[str, Any], goal_id: str = "") -> str:
    """Prefer a real project folder under agent-projects; fall back to check cwd."""
    title = str(st.get("title") or "")
    gid = str(st.get("id") or goal_id or "")
    root = _projects_root()
    candidates: list[Path] = []
    # slug from goal id: 20261119-arz-bot-...-a7f9cd → try known folders
    lower = f"{title} {gid}".lower()
    if "arz" in lower and "bot" in lower:
        candidates.append(root / "arz-bot-web-dashboard")
    if "snake" in lower:
        candidates.append(root / "browser-snake-game-demo")
    if "2048" in lower or "currency" in lower:
        candidates.append(root / "currency-themed-2048")
    # any check cwd that is under agent-projects
    for m in st.get("milestones") or []:
        if not isinstance(m, dict):
            continue
        for c in m.get("checks") or []:
            if not isinstance(c, dict):
                continue
            cwd = str(c.get("cwd") or "").strip()
            if not cwd:
                continue
            p = Path(cwd)
            if "agent-projects" in str(p).lower():
                candidates.insert(0, p)
            else:
                candidates.append(p)
    for p in candidates:
        try:
            if p.is_dir():
                return str(p.resolve())
        except OSError:
            continue
    # last resort: agent-data (legacy coder dumps)
    return str(agent_data_dir())


def _key_files(project_dir: str) -> list[dict[str, str]]:
    base = Path(project_dir)
    if not base.is_dir():
        return []
    names = [
        "README.md",
        "web_app.py",
        "database.py",
        "index.html",
        "package.json",
        "main.py",
        "app.py",
        "tests/test_web.py",
        "tests/test_admin.py",
    ]
    out: list[dict[str, str]] = []
    for rel in names:
        p = base / rel
        if p.is_file():
            out.append({"name": rel, "path": str(p)})
    # also list top-level py/html/md if few
    if len(out) < 3:
        for p in sorted(base.iterdir()):
            if p.is_file() and p.suffix.lower() in {".py", ".html", ".md", ".ts", ".tsx", ".js"}:
                item = {"name": p.name, "path": str(p)}
                if item not in out:
                    out.append(item)
            if len(out) >= 8:
                break
    return out


def _run_hint(project_dir: str, title: str = "") -> str:
    p = Path(project_dir)
    if (p / "web_app.py").is_file():
        return (
            f"cd {p}\n"
            r"C:\Users\Mostafa_Madadi\Desktop\multi gen\.venv-agent\Scripts\uvicorn.exe "
            "web_app:app --reload\n"
            "# then open http://127.0.0.1:8000"
        )
    if (p / "package.json").is_file():
        return f"cd {p}\nnpm install\nnpm run dev"
    if (p / "index.html").is_file():
        return f"Open {p / 'index.html'} in a browser"
    return f"Open folder: {p}"


def _goal_summary(st: dict[str, Any], goal_id: str = "") -> dict[str, Any]:
    project_dir = _infer_project_dir(st, goal_id)
    ms = st.get("milestones") or []
    milestones = []
    for i, m in enumerate(ms):
        if not isinstance(m, dict):
            continue
        milestones.append(
            {
                "index": i,
                "title": m.get("title"),
                "done": bool(m.get("done")),
                "evidence_session_id": m.get("evidence_session_id") or "",
            }
        )
    return {
        "id": st.get("id") or goal_id,
        "title": st.get("title") or goal_id,
        "state": st.get("state"),
        "project_dir": project_dir,
        "key_files": _key_files(project_dir),
        "run_hint": _run_hint(project_dir, str(st.get("title") or "")),
        "milestones": milestones,
        "milestones_done": sum(1 for m in milestones if m.get("done")),
        "milestones_total": len(milestones),
        "urls": (
            ["http://127.0.0.1:8000", "http://127.0.0.1:8000/admin", "http://127.0.0.1:8000/dashboard"]
            if (Path(project_dir) / "web_app.py").is_file()
            else []
        ),
    }


@app.get("/api/health")
def health() -> dict[str, Any]:
    ensure_data_layout()
    oc_ok = False
    proxy_ok = False
    try:
        proxy_ok = httpx.get(f"{PROXY}/health", timeout=2.0).status_code < 500
    except Exception:
        pass
    try:
        oc_ok = httpx.get(f"{OPENCODE}/global/health", timeout=2.0).status_code < 500
    except Exception:
        try:
            oc_ok = httpx.get(f"{OPENCODE}/", timeout=2.0).status_code < 500
        except Exception:
            pass
    return {
        "ok": True,
        "proxy": proxy_ok,
        "opencode": oc_ok,
        "agent_data": str(agent_data_dir()),
        "agent_projects": str(_projects_root()),
    }


@app.get("/api/history")
def history() -> dict[str, Any]:
    """Sidebar: projects (goals) + recent OpenCode sessions."""
    ensure_data_layout()
    goals_root = agent_data_dir() / "goals"
    projects: list[dict[str, Any]] = []
    if goals_root.is_dir():
        for d in sorted(goals_root.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
            if not d.is_dir() or d.name == "briefs" or d.name.startswith("sim-"):
                continue
            sp = d / "state.json"
            if not sp.is_file():
                continue
            try:
                st = json.loads(sp.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            summary = _goal_summary(st, d.name)
            projects.append(
                {
                    "id": summary["id"],
                    "title": summary["title"],
                    "state": summary["state"],
                    "updated_at": st.get("updated_at"),
                    "waiting_for_me": st.get("waiting_for_me") or [],
                    "milestones_done": summary["milestones_done"],
                    "milestones_total": summary["milestones_total"],
                    "kind": "goal",
                    "directory": summary["project_dir"],
                    "project_dir": summary["project_dir"],
                    "key_files": summary["key_files"],
                    "run_hint": summary["run_hint"],
                    "urls": summary["urls"],
                }
            )

    sessions: list[dict[str, Any]] = []
    try:
        r = httpx.get(f"{OPENCODE}/session", timeout=8.0)
        r.raise_for_status()
        raw = r.json()
        if isinstance(raw, list):
            items = raw
        else:
            items = list((raw or {}).get("data") or (raw or {}).get("sessions") or [])
        parsed: list[dict[str, Any]] = []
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
    except Exception as exc:  # noqa: BLE001
        return {
            "projects": projects,
            "sessions": sessions,
            "opencode_error": str(exc),
        }

    return {"projects": projects, "sessions": sessions}


@app.get("/api/goals/{goal_id}")
def goal_detail(goal_id: str) -> dict[str, Any]:
    path = agent_data_dir() / "goals" / goal_id / "state.json"
    if not path.is_file():
        raise HTTPException(404, "goal not found")
    st = json.loads(path.read_text(encoding="utf-8"))
    changelog = agent_data_dir() / "goals" / goal_id / "CHANGELOG.md"
    summary = _goal_summary(st, goal_id)
    return {
        "state": st,
        "changelog": changelog.read_text(encoding="utf-8") if changelog.is_file() else "",
        "dir": str(path.parent),
        "report": summary,
        "project_dir": summary["project_dir"],
        "key_files": summary["key_files"],
        "run_hint": summary["run_hint"],
        "urls": summary["urls"],
    }


def _editor_cmds(prefer: str) -> list[list[str]]:
    """Resolve VS Code / Cursor CLI paths (Windows-friendly)."""
    import shutil

    local = Path(os.environ.get("LOCALAPPDATA") or "")
    known = {
        "code": [
            local / "Programs" / "Microsoft VS Code" / "bin" / "code.cmd",
            local / "Programs" / "Microsoft VS Code" / "bin" / "code",
            Path(r"C:\Program Files\Microsoft VS Code\bin\code.cmd"),
        ],
        "cursor": [
            local / "Programs" / "cursor" / "resources" / "app" / "bin" / "cursor.cmd",
            local / "Programs" / "cursor" / "resources" / "app" / "bin" / "cursor",
        ],
    }
    order = ["code", "cursor"] if prefer in ("code", "vscode") else ["cursor", "code"]
    cmds: list[list[str]] = []
    for name in order:
        which = shutil.which(name)
        if which:
            cmds.append([which])
        for cand in known.get(name, []):
            if cand.is_file():
                cmds.append([str(cand)])
    # de-dupe
    seen: set[str] = set()
    out: list[list[str]] = []
    for c in cmds:
        key = c[0].lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out


@app.post("/api/open")
async def open_local(request: Request) -> dict[str, Any]:
    """Open a project folder/file in Explorer or VS Code / Cursor."""
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    if not isinstance(body, dict):
        body = {}
    raw = str(body.get("path") or "").strip()
    if not raw:
        raise HTTPException(400, "path required")
    target = str(body.get("target") or "explorer").strip().lower()
    line = body.get("line")
    try:
        line_n = int(line) if line is not None else 1
    except (TypeError, ValueError):
        line_n = 1
    p = _safe_path(raw)
    if not p.exists():
        raise HTTPException(404, f"not found: {p}")
    try:
        if target in ("code", "vscode", "cursor"):
            folder = p if p.is_dir() else p.parent
            editors = _editor_cmds(target)
            last_err = ""
            for base in editors:
                try:
                    # Reuse VS Code window: open folder, then reveal file
                    args = [*base, "-r", str(folder)]
                    subprocess.Popen(args, shell=False)
                    if p.is_file():
                        reveal = [*base, "-r", "-g", f"{p}:{line_n}"]
                        subprocess.Popen(reveal, shell=False)
                    return {
                        "ok": True,
                        "target": base[0],
                        "path": str(p),
                        "folder": str(folder),
                    }
                except Exception as exc:  # noqa: BLE001
                    last_err = str(exc)
            # shell fallback
            if p.is_file():
                subprocess.Popen(f'code -r -g "{p}:{line_n}"', shell=True)
            else:
                subprocess.Popen(f'code -r -n "{p}"', shell=True)
            return {"ok": True, "target": "code", "path": str(p), "note": last_err}
        # Explorer
        if p.is_file():
            subprocess.Popen(["explorer", "/select,", str(p)])
        else:
            subprocess.Popen(["explorer", str(p)])
        return {"ok": True, "target": "explorer", "path": str(p)}
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, f"open failed: {exc}") from exc


@app.get("/api/changes")
def list_changes(root: str = Query(...)) -> dict[str, Any]:
    """List recent / changed files in a project (git if available, else by mtime)."""
    base = _safe_path(root)
    if not base.is_dir():
        raise HTTPException(400, "not a directory")
    skip_dirs = {".git", "node_modules", "__pycache__", ".venv", ".venv-agent", ".pytest_cache", "dist", "build"}
    files: list[dict[str, Any]] = []
    for p in base.rglob("*"):
        if not p.is_file():
            continue
        if any(part in skip_dirs for part in p.parts):
            continue
        if p.name.startswith("."):
            continue
        try:
            st = p.stat()
        except OSError:
            continue
        rel = str(p.relative_to(base)).replace("\\", "/")
        files.append(
            {
                "name": p.name,
                "rel": rel,
                "path": str(p),
                "size": st.st_size,
                "mtime": int(st.st_mtime),
                "status": "file",
            }
        )
    files.sort(key=lambda x: int(x["mtime"]), reverse=True)

    git: dict[str, Any] = {"ok": False, "entries": []}
    git_dir = base / ".git"
    if git_dir.exists():
        try:
            r = subprocess.run(
                ["git", "status", "--porcelain", "-u"],
                cwd=str(base),
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            entries = []
            for line in (r.stdout or "").splitlines():
                if not line.strip():
                    continue
                code = line[:2]
                path_part = line[3:].strip().strip('"')
                if " -> " in path_part:
                    path_part = path_part.split(" -> ", 1)[-1]
                abs_path = str((base / path_part).resolve())
                entries.append(
                    {
                        "status": code.strip() or "M",
                        "rel": path_part.replace("\\", "/"),
                        "path": abs_path,
                        "name": Path(path_part).name,
                    }
                )
            git = {"ok": True, "entries": entries, "returncode": r.returncode}
        except Exception as exc:  # noqa: BLE001
            git = {"ok": False, "error": str(exc), "entries": []}

    return {
        "root": str(base),
        "files": files[:80],
        "git": git,
        "changes": git["entries"] if git.get("ok") and git.get("entries") else files[:40],
    }


@app.get("/api/diff")
def file_diff(path: str = Query(...), root: str | None = Query(None)) -> dict[str, Any]:
    """Return git diff for a file, or file contents if not in git."""
    p = _safe_path(path)
    if not p.is_file():
        raise HTTPException(404, "file not found")
    base = _safe_path(root) if root else p.parent
    git_root = None
    cur = base if base.is_dir() else base.parent
    for _ in range(8):
        if (cur / ".git").exists():
            git_root = cur
            break
        if cur.parent == cur:
            break
        cur = cur.parent

    def _read_preview() -> str:
        try:
            content = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return ""
        if len(content) > 200_000:
            return content[:200_000] + "\n…(truncated)"
        return content

    if git_root is not None:
        try:
            rel = str(p.relative_to(git_root)).replace("\\", "/")
            tracked = subprocess.run(
                ["git", "ls-files", "--error-unmatch", "--", rel],
                cwd=str(git_root),
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            if tracked.returncode != 0:
                content = _read_preview()
                if not content:
                    return {"path": str(p), "kind": "binary", "diff": ""}
                lined = "\n".join(f"+{ln}" for ln in content.splitlines())
                return {
                    "path": str(p),
                    "kind": "untracked",
                    "diff": f"--- /dev/null\n+++ b/{rel}\n{lined}",
                }
            r = subprocess.run(
                ["git", "diff", "HEAD", "--", rel],
                cwd=str(git_root),
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            diff_text = r.stdout or ""
            if diff_text.strip():
                return {"path": str(p), "kind": "git", "diff": diff_text}
            # unchanged tracked file — show content
            content = _read_preview()
            return {"path": str(p), "kind": "content", "diff": content}
        except Exception:  # noqa: BLE001
            pass

    content = _read_preview()
    if not content and p.stat().st_size > 0:
        return {"path": str(p), "kind": "binary", "diff": ""}
    return {"path": str(p), "kind": "content", "diff": content}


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
                "text": "\n\n".join(texts).strip(),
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



@app.get("/api/models")
def api_models() -> dict[str, Any]:
    """Selectable free-proxy models from config.yaml (+ display names)."""
    cfg = load_config()
    models = cfg.get("models") or {}
    out = []
    for mid, meta in models.items():
        if not isinstance(meta, dict):
            continue
        if mid == "private":
            continue
        out.append(
            {
                "id": mid,
                "name": str(meta.get("upstream_model") or mid),
                "route_class": meta.get("route_class"),
                "upstream": meta.get("upstream"),
                "upstream_model": meta.get("upstream_model"),
                "pinned": not bool(meta.get("fallback")),
            }
        )
    # stable order: gemini pins first, then routes
    def key(m):
        mid = m["id"]
        if mid.startswith("gemini"):
            return (0, mid)
        return (1, mid)
    out.sort(key=key)
    agents = [
        {"id": "manager", "name": "Manager"},
        {"id": "coder", "name": "Coder"},
        {"id": "marketer", "name": "Marketer"},
    ]
    return {"models": out, "agents": agents}



@app.post("/api/goals/{goal_id}/approve")
async def goal_approve_api(goal_id: str, request: Request) -> dict[str, Any]:
    """User-facing approve from shell chat (contract or manual check). Not for agents."""
    try:
        body = await request.json()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"invalid json: {exc}") from exc
    if not isinstance(body, dict):
        raise HTTPException(400, "expected object")
    kind = str(body.get("kind") or "contract").strip().lower()
    try:
        if kind in ("contract", "contract_md", "waiting_approval"):
            from agent.goals import goal_approve_contract

            st = goal_approve_contract(goal_id, via="shell-ui")
            return {"ok": True, "kind": "contract", "state": st.get("state"), "goal": st}
        if kind in ("manual", "check"):
            from agent.goals import goal_approve_manual

            check_id = str(body.get("check_id") or "").strip()
            if not check_id:
                raise HTTPException(400, "check_id required")
            confirm = str(body.get("confirm_check_id") or check_id).strip()
            st = goal_approve_manual(
                goal_id,
                check_id,
                approved=True,
                from_ui=True,
                confirm_check_id=confirm,
            )
            return {"ok": True, "kind": "manual", "check_id": check_id, "goal": st}
        raise HTTPException(400, "kind must be contract|manual")
    except PermissionError as e:
        raise HTTPException(403, str(e)) from e
    except Exception as e:  # noqa: BLE001
        msg = str(e)
        code = 400 if "REFUSED" in msg or "not found" in msg.lower() else 500
        if "not found" in msg.lower():
            code = 404
        raise HTTPException(code, msg) from e


@app.get("/api/files")
def list_files(root: str = Query(...)) -> dict[str, Any]:
    base = _safe_path(root)
    if not base.is_dir():
        raise HTTPException(400, "not a directory")
    skip = {".git", "node_modules", "__pycache__", ".venv", ".venv-agent"}
    entries: list[dict[str, Any]] = []
    for p in sorted(base.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
        if p.name in skip or p.name.startswith("."):
            continue
        entries.append(
            {
                "name": p.name,
                "path": str(p),
                "type": "dir" if p.is_dir() else "file",
                "size": p.stat().st_size if p.is_file() else None,
            }
        )
    return {"root": str(base), "entries": entries}


@app.get("/api/file")
def read_file(path: str = Query(...)) -> dict[str, Any]:
    p = _safe_path(path)
    if not p.is_file():
        raise HTTPException(404, "file not found")
    if p.stat().st_size > 400_000:
        raise HTTPException(413, "file too large")
    try:
        text = p.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return {"path": str(p), "binary": True, "content": ""}
    return {"path": str(p), "binary": False, "content": text}


def _mount_static() -> None:
    dist = Path(__file__).resolve().parents[1] / "web" / "dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=str(dist), html=True), name="ui")


_mount_static()


def main() -> None:
    import uvicorn

    cfg = load_config().get("console") or {}
    host = str(cfg.get("host") or "127.0.0.1")
    port = int(cfg.get("port") or 8788)
    uvicorn.run(app, host=host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
