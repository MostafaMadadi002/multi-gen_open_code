"""Load .env keys and config.yaml settings."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT_DIR / ".env"
CONFIG_PATH = ROOT_DIR / "config.yaml"

_GEMINI_KEY_PATTERN = re.compile(r"^GEMINI_API_KEY(?:_(\d+))?$")


def load_environment() -> None:
    load_dotenv(ENV_PATH, override=True)


def project_root() -> Path:
    return ROOT_DIR


def load_yaml_config() -> dict[str, Any]:
    if not CONFIG_PATH.exists():
        return {
            "default_model": os.getenv("GEMINI_MODEL", "gemini/gemini-3.6-flash"),
            "tiers": {
                "strong": "gemini/gemini-3.8-flash",
                "mid": "gemini/gemini-3.6-flash",
                "light": "gemini/gemini-3.5-flash-lite",
            },
            "roles": {},
            "workspace_dir": "workspace",
            "max_rpm": 8,
            "openrouter": {"enabled": False},
        }
    with CONFIG_PATH.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    default_model = os.getenv("GEMINI_MODEL") or data.get(
        "default_model", "gemini/gemini-3.6-flash"
    )
    data["default_model"] = default_model
    data.setdefault(
        "tiers",
        {
            "strong": "gemini/gemini-3.8-flash",
            "mid": "gemini/gemini-3.6-flash",
            "light": "gemini/gemini-3.5-flash-lite",
        },
    )
    data.setdefault("roles", {})
    data.setdefault("workspace_dir", "workspace")
    data.setdefault("max_rpm", 8)
    data.setdefault("openrouter", {"enabled": False})
    return data


def collect_gemini_keys() -> list[str]:
    """Collect GEMINI_API_KEY, GEMINI_API_KEY_1, _2, ... in numeric order."""
    load_environment()
    numbered: list[tuple[int, str]] = []
    bare: list[str] = []

    for name, value in os.environ.items():
        match = _GEMINI_KEY_PATTERN.match(name)
        if not match or not value or not value.strip():
            continue
        key = value.strip()
        index = match.group(1)
        if index is None:
            bare.append(key)
        else:
            numbered.append((int(index), key))

    numbered.sort(key=lambda item: item[0])
    keys = [key for _, key in numbered]

    seen: set[str] = set()
    ordered: list[str] = []
    for key in bare + keys:
        if key not in seen:
            seen.add(key)
            ordered.append(key)
    return ordered


def openrouter_api_key() -> str | None:
    load_environment()
    key = os.getenv("OPENROUTER_API_KEY", "").strip()
    return key or None


def workspace_path() -> Path:
    cfg = load_yaml_config()
    path = ROOT_DIR / cfg["workspace_dir"]
    path.mkdir(parents=True, exist_ok=True)
    return path


def resolve_model(role_cfg: dict[str, Any], cfg: dict[str, Any]) -> str:
    """Resolve explicit model, tier name, or default."""
    if role_cfg.get("model"):
        return str(role_cfg["model"])
    tier = role_cfg.get("tier")
    tiers = cfg.get("tiers", {})
    if tier and tier in tiers:
        return str(tiers[tier])
    return str(cfg.get("default_model", "gemini/gemini-3.6-flash"))


def role_settings(role: str) -> dict[str, Any]:
    cfg = load_yaml_config()
    role_cfg = dict(cfg.get("roles", {}).get(role, {}))
    model = resolve_model(role_cfg, cfg)
    return {
        "model": model,
        "temperature": float(role_cfg.get("temperature", 0.3)),
        "tier": role_cfg.get("tier", "mid"),
        "provider": role_cfg.get("provider", "gemini"),
        "note": role_cfg.get("note", ""),
    }


def role_roster() -> list[dict[str, Any]]:
    """UI-friendly list of roles with resolved models."""
    cfg = load_yaml_config()
    rows = []
    for role in cfg.get("roles", {}):
        settings = role_settings(role)
        rows.append({"role": role, **settings})
    return rows
