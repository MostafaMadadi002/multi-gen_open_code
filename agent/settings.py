"""Load config.yaml + .env (keys never logged in full)."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
REPO_ROOT = ROOT.parent
CONFIG_PATH = ROOT / "config.yaml"
ENV_PATH = REPO_ROOT / ".env"
AGENT_ENV_PATH = ROOT / ".env"

_GEMINI_KEY_RE = re.compile(r"^GEMINI_API_KEY(?:_(\d+))?$")


def load_env() -> None:
    if ENV_PATH.exists():
        load_dotenv(ENV_PATH, override=True)
    if AGENT_ENV_PATH.exists():
        load_dotenv(AGENT_ENV_PATH, override=True)


def mask_key(key: str) -> str:
    key = key.strip()
    if len(key) <= 4:
        return "****"
    return f"…{key[-4:]}"


def load_config() -> dict[str, Any]:
    with CONFIG_PATH.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def gemini_keys() -> list[str]:
    load_env()
    numbered: list[tuple[int, str]] = []
    bare: list[str] = []
    for name, value in os.environ.items():
        m = _GEMINI_KEY_RE.match(name)
        if not m or not value or not value.strip():
            continue
        key = value.strip()
        idx = m.group(1)
        if idx is None:
            bare.append(key)
        else:
            numbered.append((int(idx), key))
    numbered.sort(key=lambda t: t[0])
    keys = bare + [k for _, k in numbered]
    seen: set[str] = set()
    out: list[str] = []
    for k in keys:
        if k not in seen:
            seen.add(k)
            out.append(k)
    return out


def openrouter_key() -> str | None:
    load_env()
    k = os.getenv("OPENROUTER_API_KEY", "").strip()
    return k or None
