"""HMAC integrity chain for goal state.json (CLI/MCP only; key outside agent-data)."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from pathlib import Path
from typing import Any

# Outside agent-data and typical project trees agents are allowed to edit.
SECRET_DIR = Path.home() / ".agent-runner"
SECRET_PATH = SECRET_DIR / "goal_mac.key"

GENESIS = "genesis"
ALG = "HMAC-SHA256"


class GoalIntegrityError(ValueError):
    """Raised when state.json MAC/chain is missing-invalid or forged."""


def secret_key() -> bytes:
    """Load or create the MAC key. Only the agent CLI/MCP process should call this."""
    SECRET_DIR.mkdir(parents=True, exist_ok=True)
    if not SECRET_PATH.is_file():
        key = os.urandom(32)
        SECRET_PATH.write_bytes(key)
        try:
            os.chmod(SECRET_PATH, 0o600)
        except OSError:
            pass
        return key
    return SECRET_PATH.read_bytes()


def strip_integrity(state: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in state.items() if k != "_integrity"}


def content_hash(state: dict[str, Any]) -> str:
    payload = strip_integrity(state)
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def compute_mac(*, prev_hash: str, content: str, key: bytes | None = None) -> str:
    key = key if key is not None else secret_key()
    msg = f"{prev_hash}:{content}".encode("utf-8")
    return hmac.new(key, msg, hashlib.sha256).hexdigest()


def seal_state(state: dict[str, Any], *, prev_hash: str) -> dict[str, Any]:
    """Attach _integrity to state (mutates and returns state)."""
    ch = content_hash(state)
    mac = compute_mac(prev_hash=prev_hash, content=ch)
    state["_integrity"] = {
        "prev_hash": prev_hash,
        "content_hash": ch,
        "mac": mac,
        "alg": ALG,
    }
    return state


def verify_state(state: dict[str, Any], *, require_signed: bool = False) -> str:
    """Verify MAC. Returns 'ok' | 'unsigned'. Raises GoalIntegrityError if forged."""
    integ = state.get("_integrity")
    if not integ:
        if require_signed:
            raise GoalIntegrityError(
                "REFUSED: state.json has no integrity seal — refuse to load"
            )
        return "unsigned"
    if not isinstance(integ, dict):
        raise GoalIntegrityError("REFUSED: state.json _integrity is invalid")
    prev = str(integ.get("prev_hash") or "")
    stored_ch = str(integ.get("content_hash") or "")
    stored_mac = str(integ.get("mac") or "")
    actual_ch = content_hash(state)
    if stored_ch != actual_ch:
        raise GoalIntegrityError(
            "REFUSED: state.json integrity content_hash mismatch "
            "(file was tampered after seal)"
        )
    expected = compute_mac(prev_hash=prev, content=actual_ch)
    if not hmac.compare_digest(expected, stored_mac):
        raise GoalIntegrityError(
            "REFUSED: state.json integrity MAC invalid "
            "(forged or wrong key)"
        )
    return "ok"


def prev_hash_from_file(previous: dict[str, Any] | None) -> str:
    if not previous:
        return GENESIS
    integ = previous.get("_integrity")
    if isinstance(integ, dict) and integ.get("content_hash"):
        return str(integ["content_hash"])
    return content_hash(previous)
