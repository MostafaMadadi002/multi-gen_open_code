"""Real skills/model info for manager (Persian ready text)."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

from agent.proxy.attempt_log import ATTEMPTS_PATH
from agent.settings import load_config

OC = Path.home() / "AppData" / "Roaming" / "npm" / "opencode.cmd"
AGENTS_DIR = Path.home() / ".config" / "opencode" / "agents"
SKILLS_DIR = Path.home() / ".config" / "opencode" / "skills"


def _parse_frontmatter_skills(agent: str) -> tuple[dict[str, str], str]:
    """Return (skill_pattern -> allow|deny|ask, model)."""
    path = AGENTS_DIR / f"{agent}.md"
    if not path.is_file():
        return {}, ""
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        return {}, ""
    end = text.find("\n---", 3)
    if end < 0:
        return {}, ""
    fm = text[3:end]
    model = ""
    for ln in fm.splitlines():
        if ln.startswith("model:"):
            model = ln.split(":", 1)[1].strip()
    skills: dict[str, str] = {}
    in_skill = False
    for ln in fm.splitlines():
        if re.match(r"^skill:\s*$", ln):
            in_skill = True
            continue
        if in_skill:
            if re.match(r"^[a-zA-Z]", ln) and not ln.startswith(" "):
                break
            m = re.match(r'^\s+"?([^":]+)"?\s*:\s*(allow|deny|ask)\s*$', ln)
            if m:
                skills[m.group(1).strip().strip('"')] = m.group(2)
    return skills, model


def _installed_skills() -> list[str]:
    if not SKILLS_DIR.is_dir():
        return []
    out = []
    for d in sorted(SKILLS_DIR.iterdir()):
        if d.is_dir() and (d / "SKILL.md").is_file():
            out.append(d.name)
    return out


def _debug_agent(agent: str) -> dict[str, Any]:
    if not OC.is_file():
        return {"error": f"opencode.cmd missing: {OC}"}
    try:
        proc = subprocess.run(
            [str(OC), "debug", "agent", agent],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            cwd=str(Path.home() / "agent-data"),
        )
    except Exception as e:  # noqa: BLE001
        return {"error": repr(e)}
    raw = (proc.stdout or "").strip()
    if not raw:
        raw = (proc.stderr or "").strip()
    # stdout may include banner; find first {
    i = raw.find("{")
    if i < 0:
        return {"error": "no json", "rc": proc.returncode, "raw_head": raw[:200]}
    try:
        return json.loads(raw[i:])
    except json.JSONDecodeError:
        return {"error": "json decode", "raw_head": raw[i : i + 200]}


def _allowed_from_debug(dbg: dict[str, Any], front: dict[str, str]) -> list[str]:
    """Prefer explicit frontmatter allow list; else infer from debug permission skill entries."""
    allowed = sorted([k for k, v in front.items() if v == "allow" and k != "*"])
    if allowed:
        return allowed
    # fallback: look for skill permissions in debug dump
    perms = dbg.get("permission") or []
    found = []
    for p in perms:
        if not isinstance(p, dict):
            continue
        if str(p.get("permission") or "") != "skill":
            continue
        if str(p.get("action") or "") != "allow":
            continue
        pat = str(p.get("pattern") or "").strip()
        if pat and pat != "*":
            found.append(pat)
    return sorted(set(found))


def skills_info(agent: str = "manager") -> dict[str, Any]:
    ag = (agent or "manager").strip() or "manager"
    front, model = _parse_frontmatter_skills(ag)
    installed = _installed_skills()
    dbg = _debug_agent(ag)
    allowed = _allowed_from_debug(dbg if "error" not in dbg else {}, front)
    denied = sorted([k for k, v in front.items() if v == "deny"])
    # If "*" deny with specific allows — typical pattern
    star = front.get("*")
    lines = [
        f"skills برای agent={ag}:",
        f"- model در agent.md: {(model or '(not stated)').replace('free-proxy/', 'free-proxy ')}",
        f"- skills نصب‌شده روی disk: {', '.join(installed) if installed else '(none)'}",
        f"- skills مجاز (allow): {', '.join(allowed) if allowed else '(none)'}",
    ]
    if star == "deny":
        lines.append("- سایر skills: deny (*)")
    if denied and denied != ["*"]:
        lines.append(f"- deny صریح: {', '.join(denied)}")
    if "error" in dbg:
        lines.append(f"- opencode debug agent: {dbg.get('error')}")
    else:
        lines.append("- منبع: agent.md + `opencode debug agent`")
    text = "\n".join(lines)
    return {
        "ok": True,
        "verbatim": True,
        "instruction": "Forward the text field unchanged.",
        "agent": ag,
        "installed": installed,
        "allowed": allowed,
        "denied": denied,
        "model": model,
        "text": text,
    }


def _route_chain(route_id: str) -> list[str]:
    cfg = load_config()
    m = (cfg.get("models") or {}).get(route_id) or {}
    chain = [f"{m.get('upstream')}/{m.get('upstream_model')}"]
    for fb in m.get("fallback") or []:
        chain.append(f"{fb.get('upstream')}/{fb.get('upstream_model')}")
    return chain


def _last_attempt(route_id: str = "public-manager") -> dict[str, Any] | None:
    if not ATTEMPTS_PATH.is_file():
        return None
    last = None
    for line in ATTEMPTS_PATH.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(row, dict):
            continue
        if str(row.get("tier") or "") == route_id:
            last = row
    return last


def model_info(route_id: str = "public-manager") -> dict[str, Any]:
    rid = (route_id or "public-manager").strip() or "public-manager"
    # Prefer manager.md model
    _, mgr_model = _parse_frontmatter_skills("manager")
    if mgr_model.startswith("free-proxy/"):
        rid = mgr_model.split("/", 1)[1]
    chain = _route_chain(rid)
    last = _last_attempt(rid)
    lines = [
        "مدل و route فعلی manager:",
        f"- OpenCode model: free-proxy {rid}",
        f"- زنجیره route: {' → '.join(chain)}",
    ]
    if last:
        lines.append(
            f"- آخرین upstream واقعی: {last.get('upstream') or '?'} / {last.get('upstream_model')}"
        )
        lines.append(f"- key: {last.get('key_label') or last.get('key') or '?'}")
        lines.append(f"- status: {last.get('status')}")
        lines.append(f"- time: {last.get('time')}")
    else:
        lines.append("- هنوز attempt برای این route در proxy_attempts.jsonl نیست.")
    text = "\n".join(lines)
    return {
        "ok": True,
        "verbatim": True,
        "instruction": "Forward the text field unchanged.",
        "route": rid,
        "chain": chain,
        "last_attempt": last,
        "text": text,
    }
