"""Validate OpenCode config + agent/command frontmatter against known V1.19.5 shapes."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import yaml

PERMISSION_SCALAR = {"allow", "ask", "deny"}
# Keys that historically invalidated the whole config when given wrong shapes
WEBFETCH_BAD_OBJECT = (
    "permission.webfetch must be a scalar allow|ask|deny in OpenCode 1.19.5 V1 "
    "(URL-pattern object maps invalidate the whole agent file)."
)


def _config_dir() -> Path:
    return Path.home() / ".config" / "opencode"


def _parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text
    meta = yaml.safe_load(parts[1]) or {}
    if not isinstance(meta, dict):
        raise ValueError("frontmatter is not a mapping")
    return meta, parts[2]


def _check_permission_value(path: str, key: str, val: Any, errors: list[str]) -> None:
    loc = f"{path} permission.{key}"
    if key in ("webfetch", "websearch", "edit", "bash", "task", "skill", "read", "external_directory"):
        if key == "webfetch" and isinstance(val, dict):
            # Detect the exact earlier mistake
            errors.append(f"{loc}: {WEBFETCH_BAD_OBJECT} got object keys={list(val.keys())}")
            return
        if key == "websearch" and isinstance(val, dict):
            errors.append(f"{loc}: must be scalar allow|ask|deny, got object")
            return
        if isinstance(val, str):
            if val not in PERMISSION_SCALAR:
                errors.append(f"{loc}: invalid scalar {val!r}")
            return
        if isinstance(val, dict):
            for pk, pv in val.items():
                if not isinstance(pv, str) or pv not in PERMISSION_SCALAR:
                    errors.append(f"{loc}.{pk}: want allow|ask|deny, got {pv!r}")
            return
        errors.append(f"{loc}: unexpected type {type(val).__name__}")


def validate_agent_file(path: Path) -> list[str]:
    errors: list[str] = []
    try:
        text = path.read_text(encoding="utf-8")
        meta, _ = _parse_frontmatter(text)
    except Exception as exc:  # noqa: BLE001
        return [f"{path}: cannot parse: {exc}"]
    perm = meta.get("permission")
    if perm is None:
        return errors
    if not isinstance(perm, dict):
        return [f"{path}: permission must be a mapping"]
    for k, v in perm.items():
        _check_permission_value(str(path), str(k), v, errors)
    mode = meta.get("mode")
    if mode is not None and mode not in ("primary", "subagent", "all"):
        errors.append(f"{path}: mode must be primary|subagent|all, got {mode!r}")
    return errors


def validate_command_file(path: Path) -> list[str]:
    errors: list[str] = []
    try:
        text = path.read_text(encoding="utf-8")
        meta, body = _parse_frontmatter(text)
    except Exception as exc:  # noqa: BLE001
        return [f"{path}: cannot parse: {exc}"]
    if not body.strip() and "template" not in meta:
        errors.append(f"{path}: command body/template empty")
    agent = meta.get("agent")
    if agent is not None and not isinstance(agent, str):
        errors.append(f"{path}: agent must be string")
    return errors


def validate_opencode_jsonc(path: Path) -> list[str]:
    errors: list[str] = []
    raw = path.read_text(encoding="utf-8-sig")
    # strip // comments for a best-effort parse
    cleaned = re.sub(r"^\s*//.*?$", "", raw, flags=re.M)
    cleaned = re.sub(r"/\*.*?\*/", "", cleaned, flags=re.S)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        return [f"{path}: JSON parse error: {exc}"]
    if "default_agent" in data and not isinstance(data["default_agent"], str):
        errors.append(f"{path}: default_agent must be string")
    if "mcp" in data and not isinstance(data["mcp"], dict):
        errors.append(f"{path}: mcp must be object")
    return errors


def run_config_doctor(*, inject_bad_webfetch_example: bool = False) -> dict[str, Any]:
    root = _config_dir()
    errors: list[str] = []
    checked: list[str] = []
    cfg = root / "opencode.jsonc"
    if not cfg.is_file():
        cfg = root / "opencode.json"
    if cfg.is_file():
        checked.append(str(cfg))
        errors.extend(validate_opencode_jsonc(cfg))
    else:
        errors.append(f"missing opencode.json(c) under {root}")

    agents_dir = root / "agents"
    if agents_dir.is_dir():
        for p in sorted(agents_dir.glob("*.md")):
            checked.append(str(p))
            errs = validate_agent_file(p)
            if inject_bad_webfetch_example and p.name == "marketer.md":
                # synthetic demonstration of the earlier bug
                fake = (
                    f"{p} permission.webfetch: {WEBFETCH_BAD_OBJECT} "
                    'got object keys=["*", "https://remotive.com/*"]'
                )
                errors.append(fake)
            errors.extend(errs)

    for dname in ("commands", "command"):
        cdir = root / dname
        if not cdir.is_dir():
            continue
        for p in sorted(cdir.glob("*.md")):
            checked.append(str(p))
            errors.extend(validate_command_file(p))

    return {
        "ok": len(errors) == 0,
        "checked": checked,
        "errors": errors,
        "config_dir": str(root),
    }


def print_config_doctor(report: dict[str, Any]) -> None:
    print(f"config_dir: {report.get('config_dir')}")
    print(f"checked: {len(report.get('checked') or [])} files")
    if report.get("ok"):
        print("overall: PASS")
        return
    print("overall: FAIL")
    for e in report.get("errors") or []:
        print(f"ERROR: {e}")
