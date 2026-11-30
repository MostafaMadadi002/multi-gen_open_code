"""Validated goal checks schema (canonical source: state.json via goal_set_checks)."""

from __future__ import annotations

import json
import re
from typing import Any

CHECK_TYPES = frozenset({"runnable", "manual", "doc"})
CHECK_KINDS = frozenset({"test", "file", "assert", "other", ""})
MILESTONE_TYPES = frozenset({"code", "doc"})
DEFAULT_TIMEOUT_S = 120

TEST_CMD_RE = re.compile(
    r"(pytest|\bnode\b.*\btest\b|npm\s+test|npx\s+.*test|playwright|vitest|jest\b)",
    re.I,
)
FILE_ONLY_RE = re.compile(
    r"(Path\(.*\)\.is_file\(\)|os\.path\.exists|Test-Path|\.exists\(\)|glob\(['\"].*\*\.png)",
    re.I,
)


class CheckValidationError(ValueError):
    """Field-level validation failure for checks[]."""

    def __init__(self, errors: list[str]):
        self.errors = list(errors)
        super().__init__("REFUSED: invalid checks:\n" + "\n".join(f"  - {e}" for e in self.errors))


def infer_kind(command: str, explicit: str = "") -> str:
    k = (explicit or "").strip().lower()
    if k in CHECK_KINDS and k:
        return k
    cmd = command or ""
    if TEST_CMD_RE.search(cmd):
        return "test"
    if FILE_ONLY_RE.search(cmd) and "assert" in cmd.lower() and not TEST_CMD_RE.search(cmd):
        return "file"
    if "assert" in cmd.lower():
        return "assert"
    return "other" if cmd.strip() else ""


def validate_check_entry(
    raw: Any,
    *,
    index: int,
    milestone: int,
) -> dict[str, Any]:
    prefix = f"checks[{index}]"
    errors: list[str] = []
    if not isinstance(raw, dict):
        raise CheckValidationError([f"{prefix}: must be an object"])

    cid = raw.get("id")
    if not isinstance(cid, str) or not cid.strip():
        errors.append(f"{prefix}.id: required non-empty string")
    ctype = str(raw.get("type") or "").strip().lower()
    if ctype not in CHECK_TYPES:
        errors.append(f"{prefix}.type: must be runnable|manual|doc, got {raw.get('type')!r}")

    command = raw.get("command", "")
    if command is None:
        command = ""
    if not isinstance(command, str):
        errors.append(f"{prefix}.command: must be string")
        command = ""

    cwd = raw.get("cwd", "")
    if cwd is None:
        cwd = ""
    if not isinstance(cwd, str):
        errors.append(f"{prefix}.cwd: must be string")
        cwd = ""

    # expect_exit
    if "expect_exit" not in raw and ctype == "runnable":
        errors.append(f"{prefix}.expect_exit: required for type=runnable")
        expect_exit = 0
    else:
        try:
            expect_exit = int(raw.get("expect_exit", 0))
        except (TypeError, ValueError):
            errors.append(f"{prefix}.expect_exit: must be int, got {raw.get('expect_exit')!r}")
            expect_exit = 0

    # expect_substring (alias expect_stdout_contains)
    expect_sub = raw.get("expect_substring", raw.get("expect_stdout_contains", ""))
    if expect_sub is None:
        expect_sub = ""
    if not isinstance(expect_sub, str):
        errors.append(f"{prefix}.expect_substring: must be string")
        expect_sub = ""

    try:
        timeout = int(raw.get("timeout", raw.get("timeout_s", DEFAULT_TIMEOUT_S)))
        if timeout <= 0 or timeout > 3600:
            errors.append(f"{prefix}.timeout: must be 1..3600 seconds")
    except (TypeError, ValueError):
        errors.append(f"{prefix}.timeout: must be int")
        timeout = DEFAULT_TIMEOUT_S

    kind_raw = str(raw.get("kind") or "").strip().lower()
    if kind_raw and kind_raw not in CHECK_KINDS:
        errors.append(f"{prefix}.kind: must be test|file|assert|other, got {kind_raw!r}")

    if ctype == "runnable" and not command.strip():
        errors.append(f"{prefix}.command: required non-empty for type=runnable")
    if ctype in ("manual", "doc") and command.strip():
        # allowed but ignored; no error
        pass

    ms = raw.get("milestone", milestone)
    try:
        ms_i = int(ms)
    except (TypeError, ValueError):
        errors.append(f"{prefix}.milestone: must be int")
        ms_i = int(milestone)
    if ms_i != int(milestone):
        errors.append(
            f"{prefix}.milestone: must equal goal_set_checks milestone={milestone}, got {ms_i}"
        )

    if errors:
        raise CheckValidationError(errors)

    kind = infer_kind(command, kind_raw) if ctype == "runnable" else (kind_raw or "")
    return {
        "id": str(cid).strip(),
        "type": ctype,
        "kind": kind,
        "command": command,
        "cwd": cwd,
        "expect_exit": expect_exit,
        "expect_substring": expect_sub,
        "timeout": timeout,
        "milestone": int(milestone),
    }


def validate_checks_list(checks: Any, *, milestone: int) -> list[dict[str, Any]]:
    if not isinstance(checks, list):
        raise CheckValidationError(["checks: must be a JSON array"])
    if not checks:
        raise CheckValidationError(["checks: must be non-empty"])
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    all_errors: list[str] = []
    for i, raw in enumerate(checks):
        try:
            entry = validate_check_entry(raw, index=i, milestone=milestone)
        except CheckValidationError as exc:
            all_errors.extend(exc.errors)
            continue
        if entry["id"] in seen:
            all_errors.append(f"checks[{i}].id: duplicate id {entry['id']!r}")
            continue
        seen.add(entry["id"])
        out.append(entry)
    if all_errors:
        raise CheckValidationError(all_errors)
    return out


def require_test_for_code_milestone(
    checks: list[dict[str, Any]],
    *,
    milestone_type: str,
    milestone_index: int,
) -> None:
    mt = (milestone_type or "code").lower()
    if mt not in MILESTONE_TYPES:
        raise CheckValidationError(
            [f"milestones[{milestone_index}].type: must be code|doc, got {milestone_type!r}"]
        )
    if mt != "code":
        return
    runnable = [c for c in checks if c.get("type") == "runnable"]
    tests = [c for c in runnable if c.get("kind") == "test"]
    if not tests:
        raise CheckValidationError(
            [
                f"milestones[{milestone_index}] type=code: require at least one runnable "
                "check with kind=test (pytest / node test / playwright). "
                "File-existence-only checks are only allowed for type=doc milestones."
            ]
        )
    # file-only checks forbidden as the sole runnable proof for code
    for c in runnable:
        if c.get("kind") == "file":
            raise CheckValidationError(
                [
                    f"checks id={c['id']!r}: kind=file (file existence only) is not allowed "
                    f"on code milestone {milestone_index}; use a kind=test check."
                ]
            )


def render_checks_fence(all_checks: list[dict[str, Any]]) -> str:
    """Canonical CONTRACT.md machine block (generated only)."""
    payload = []
    for c in all_checks:
        payload.append(
            {
                "id": c["id"],
                "type": c["type"],
                "kind": c.get("kind") or "",
                "command": c.get("command") or "",
                "cwd": c.get("cwd") or "",
                "expect_exit": int(c.get("expect_exit", 0)),
                "expect_substring": c.get("expect_substring") or "",
                "timeout": int(c.get("timeout") or DEFAULT_TIMEOUT_S),
                "milestone": int(c["milestone"]),
            }
        )
    body = json.dumps(payload, indent=2, ensure_ascii=False)
    return (
        "## Checks (validated — write only via agent-data_goal_set_checks)\n\n"
        "```checks\n"
        f"{body}\n"
        "```\n"
    )


CHECKS_FENCE_RE = re.compile(
    r"## Checks \(validated.*?\n+```checks\s*\n(.*?)```",
    re.IGNORECASE | re.DOTALL,
)
LEGACY_FENCE_RE = re.compile(
    r"```(?:json)?\s*checks\s*\n(.*?)```",
    re.IGNORECASE | re.DOTALL,
)


def validate_contract_md_text(text: str, *, expected: list[dict[str, Any]] | None = None) -> list[str]:
    """Return field errors if CONTRACT machine block is missing/invalid/out of sync."""
    errors: list[str] = []
    m = CHECKS_FENCE_RE.search(text) or LEGACY_FENCE_RE.search(text)
    if not m:
        if expected:
            errors.append("CONTRACT.md: missing validated ```checks block (use goal_set_checks)")
        return errors
    try:
        payload = json.loads(m.group(1).strip())
    except json.JSONDecodeError as exc:
        return [f"CONTRACT.md checks JSON: {exc}"]
    if isinstance(payload, dict) and "checks" in payload:
        payload = payload["checks"]
    if not isinstance(payload, list):
        return ["CONTRACT.md checks: must be a JSON array"]
    try:
        # validate each; milestone taken from entry
        for i, raw in enumerate(payload):
            if not isinstance(raw, dict):
                errors.append(f"CONTRACT.md checks[{i}]: must be object")
                continue
            ms = int(raw.get("milestone", 0))
            validate_check_entry(raw, index=i, milestone=ms)
    except CheckValidationError as exc:
        errors.extend(exc.errors)
    if expected is not None and not errors:
        # compare ids+commands loosely
        exp_ids = [(c["id"], c["type"], c.get("command") or "") for c in expected]
        got_ids = []
        for raw in payload:
            if isinstance(raw, dict):
                got_ids.append(
                    (str(raw.get("id")), str(raw.get("type")), str(raw.get("command") or ""))
                )
        if exp_ids != got_ids:
            errors.append(
                "CONTRACT.md checks out of sync with state.json — re-run goal_set_checks"
            )
    return errors
