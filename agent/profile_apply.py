"""Show a diff of pending proposals merged into profile.md; apply on confirmation."""

from __future__ import annotations

import difflib
import re

from agent.data_paths import ensure_data_layout, profile_path, profile_pending_path


def _pending_blocks() -> list[tuple[str, str]]:
    """Return list of (kind, body) where kind is 'style' or 'general'."""
    pending = profile_pending_path()
    if not pending.exists():
        return []
    text = pending.read_text(encoding="utf-8")
    parts = re.split(r"(?m)^## Proposal ", text)
    out: list[tuple[str, str]] = []
    for part in parts[1:]:
        body = part.split("\n", 1)[-1].strip() if part else ""
        if not body:
            continue
        if re.search(r"(?im)^##\s*Style\b", body) or body.lstrip().lower().startswith("## style"):
            out.append(("style", body))
        elif re.match(r"(?is)^\s*##\s*Style\b", body):
            out.append(("style", body))
        elif "\n## Style" in body or body.strip().startswith("## Style"):
            out.append(("style", body))
        else:
            # Also treat bodies that are only Style bullets after a Style header line
            if re.search(r"(?im)^##\s*Style\s*$", body, flags=re.M) or re.search(
                r"(?im)^Style notes", body
            ):
                out.append(("style", body))
            else:
                out.append(("general", body))
    return out


def _extract_style_bullets(body: str) -> str:
    """Normalize a Style proposal body to a ## Style section."""
    # Drop leading ## Style if present; keep bullets
    body = re.sub(r"(?im)^##\s*Style\s*\n?", "", body).strip()
    lines = [ln for ln in body.splitlines() if ln.strip()]
    bullets = []
    for ln in lines:
        s = ln.strip()
        if s.startswith("-") or s.startswith("*"):
            bullets.append(s if s.startswith("-") else "- " + s.lstrip("* ").strip())
        else:
            bullets.append(f"- {s}")
    return "## Style\n" + "\n".join(bullets) + "\n"


def proposed_profile_text() -> str | None:
    """Merge pending into profile: Style section + NEEDS CONFIRMATION bullets."""
    ensure_data_layout()
    blocks = _pending_blocks()
    if not blocks:
        return None
    current = profile_path().read_text(encoding="utf-8")
    style_parts = [_extract_style_bullets(b) for k, b in blocks if k == "style"]
    general = [b for k, b in blocks if k == "general"]

    text = current
    if style_parts:
        combined_style = "## Style\n"
        seen: set[str] = set()
        for sp in style_parts:
            for ln in sp.splitlines():
                if ln.startswith("-"):
                    if ln not in seen:
                        seen.add(ln)
                        combined_style += ln + "\n"
        if re.search(r"(?im)^##\s*Style\b", text):
            # Replace existing Style section through next ## or EOF
            text = re.sub(
                r"(?ims)^##\s*Style\b.*?(?=^##\s|\Z)",
                combined_style + "\n",
                text,
                count=1,
            )
        else:
            # Insert Style before NEEDS CONFIRMATION if present
            if re.search(r"(?im)^##\s*NEEDS CONFIRMATION\b", text):
                text = re.sub(
                    r"(?im)^##\s*NEEDS CONFIRMATION\b",
                    combined_style + "\n## NEEDS CONFIRMATION",
                    text,
                    count=1,
                )
            else:
                text = text.rstrip() + "\n\n" + combined_style

    if general:
        block = "\n".join(f"- PENDING APPLY: {s}" for s in general)
        if re.search(r"(?im)^##\s*NEEDS CONFIRMATION\b", text):
            text = text.rstrip() + "\n" + block + "\n"
        else:
            text = text.rstrip() + "\n\n## NEEDS CONFIRMATION\n" + block + "\n"

    return text


def pending_diff() -> str:
    ensure_data_layout()
    proposed = proposed_profile_text()
    if proposed is None:
        return "(no pending profile changes)"
    current = profile_path().read_text(encoding="utf-8").splitlines(keepends=True)
    new = proposed.splitlines(keepends=True)
    diff = "".join(
        difflib.unified_diff(
            current,
            new,
            fromfile="profile.md",
            tofile="profile.md (with pending)",
            n=3,
        )
    )
    return diff or "(no textual differences)"


def apply_pending(*, yes: bool | None = None) -> str:
    ensure_data_layout()
    proposed = proposed_profile_text()
    if proposed is None:
        return "Nothing to apply (profile.pending.md has no proposals)."
    diff = pending_diff()
    print(diff)
    if yes is None:
        ans = input("Apply pending profile to profile.md? [y/N] ").strip().lower()
        yes = ans in ("y", "yes")
    if not yes:
        return "Aborted; profile.md unchanged."
    profile_path().write_text(proposed, encoding="utf-8")
    profile_pending_path().write_text(
        "# Pending profile updates\n\n(Empty. Agents may append proposals here via "
        "`memory_propose_update`. Apply with `python -m agent profile apply`.)\n",
        encoding="utf-8",
    )
    return "Applied. profile.md updated; profile.pending.md cleared."
