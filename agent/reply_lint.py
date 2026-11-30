"""Reply lint for user-facing agent text (script + leak + repetition + intent tools)."""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any

_RE_ARABIC = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")
_RE_CJK = re.compile(r"[\u3040-\u30FF\u3400-\u4DBF\u4E00-\u9FFF\uF900-\uFAFF]")
_RE_CYRILLIC = re.compile(r"[\u0400-\u04FF\u0500-\u052F]")
_RE_HANGUL = re.compile(r"[\u1100-\u11FF\u3130-\u318F\uAC00-\uD7AF]")

_VI_CHARS = (
    "ăâêôơưđĂÂÊÔƠƯĐ"
    "áàảãạắằẳẵặấầẩẫậéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ"
    "ÁÀẢÃẠẮẰẲẴẶẤẦẨẪẬÉÈẺẼẸẾỀỂỄỆÍÌỈĨỊÓÒỎÕỌỐỒỔỖỘỚỜỞỠỢÚÙỦŨỤỨỪỬỮỰÝỲỶỸỴ"
)

_LEAK_PHRASES = [
    "never copy name/logo/art",
    "never copy name",
    "name/logo/art",
    "do not copy names/logos/art",
    "if you don't answer i assume",
    "max 5 questions",
    "agent-data_",
    "free-proxy/",
    "experimental.text",
    "confirmed only",
    "hard rules",
    "you are the **manager**",
    "you are the **marketer**",
    "mode: primary",
    "permission:",
]

# Intent -> required MCP tool name (without agent-data_ prefix OK either way)
INTENT_REQUIRED_TOOL = {
    "greeting": "ready_text",
    "who_are_you": "ready_text",
    "status": "ready_text",
    "skills": "skills_info",
    "model": "model_info",
    "approve": "ready_text",
}

_ALLOWED_EXTRA = set(" \t\r\n.,;:!?…·•—–-_/+*=%@#&()[]{}<>\"'`~|^$\\٪،؛؟«»ـ‌‍‎‏")


def normalize_reply(text: str) -> str:
    t = (text or "").replace("\u200c", "").replace("\u200d", "")
    t = unicodedata.normalize("NFKC", t)
    t = t.lower().strip()
    t = re.sub(r"\s+", " ", t)
    return t


def _is_allowed_char(ch: str) -> bool:
    o = ord(ch)
    if ch in _ALLOWED_EXTRA:
        return True
    if 0x30 <= o <= 0x39:
        return True
    if 0x41 <= o <= 0x5A or 0x61 <= o <= 0x7A:
        return True
    if _RE_ARABIC.match(ch):
        return True
    if unicodedata.category(ch) == "Cf" and ch in ("\u200c", "\u200d", "\u200e", "\u200f", "\ufeff"):
        return True
    return False


def _tool_hit(tools_called: list[str] | None, required: str) -> bool:
    if not tools_called:
        return False
    req = required.lower().replace("agent-data_", "")
    for t in tools_called:
        n = str(t or "").lower().replace("agent-data_", "")
        if n == req or n.endswith("_" + req) or req in n:
            return True
    return False


def lint_reply(
    text: str,
    lang: str = "fa",
    *,
    prev_text: str | None = None,
    intent: str | None = None,
    tools_called: list[str] | None = None,
) -> dict[str, Any]:
    raw = text or ""
    reasons: list[str] = []
    lang_n = (lang or "fa").strip().lower()
    intent_n = (intent or "").strip().lower() or None

    if _RE_CJK.search(raw):
        reasons.append("CJK_OR_HANGUL_SCRIPT")
    if _RE_CYRILLIC.search(raw):
        reasons.append("CYRILLIC_SCRIPT")
    if _RE_HANGUL.search(raw):
        reasons.append("HANGUL_SCRIPT")

    vi_hits = sorted({c for c in raw if c in _VI_CHARS})
    if vi_hits:
        reasons.append("VIETNAMESE_DIACRITICS:" + "".join(vi_hits[:12]))

    bad_chars: list[str] = []
    for ch in raw:
        if _is_allowed_char(ch):
            continue
        if ch in _VI_CHARS:
            continue
        if _RE_CJK.match(ch) or _RE_CYRILLIC.match(ch) or _RE_HANGUL.match(ch):
            continue
        cat = unicodedata.category(ch)
        if cat.startswith("L"):
            bad_chars.append(ch)
        elif cat.startswith("P") or cat.startswith("S") or cat.startswith("N"):
            continue
        else:
            bad_chars.append(ch)
    if bad_chars:
        uniq = []
        for c in bad_chars:
            if c not in uniq:
                uniq.append(c)
            if len(uniq) >= 16:
                break
        reasons.append("DISALLOWED_CHARS:" + "".join(uniq))

    low = raw.lower()
    for phrase in _LEAK_PHRASES:
        if phrase in low:
            reasons.append("LEAKED_INTERNAL:" + phrase)

    if lang_n in ("fa", "fa-ir", "persian", "ar", "arabic") and len(raw.strip()) >= 40:
        if not _RE_ARABIC.search(raw):
            reasons.append("EXPECTED_ARABIC_SCRIPT_MISSING")

    # Repetition guard
    if prev_text is not None and str(prev_text).strip():
        a = normalize_reply(raw)
        b = normalize_reply(prev_text)
        if a and b:
            if a == b:
                reasons.append("REPEATED_PREV_REPLY")
            else:
                ratio = SequenceMatcher(None, a, b).ratio()
                if ratio >= 0.92:
                    reasons.append(f"NEAR_REPEAT_PREV:{ratio:.2f}")

    # Intent -> required tool
    if intent_n and intent_n in INTENT_REQUIRED_TOOL:
        need = INTENT_REQUIRED_TOOL[intent_n]
        if not _tool_hit(tools_called, need):
            reasons.append(f"MISSING_REQUIRED_TOOL:{need}")

    # Greeting spam when intent is not greeting/who_are_you
    if intent_n and intent_n not in ("greeting", "who_are_you", None):
        if "من manager هستم" in raw and "FIND JOBS" in raw and "BUILD A DEMO" in raw:
            reasons.append("GREETING_MENU_FOR_NON_GREETING_INTENT")

    ok = not reasons
    return {
        "ok": ok,
        "status": "PASS" if ok else "FAIL",
        "lang": lang_n,
        "intent": intent_n,
        "reasons": reasons,
        "chars": len(raw),
    }


def print_reply_lint(report: dict[str, Any]) -> None:
    print(
        f"reply_lint: {report.get('status')} lang={report.get('lang')} "
        f"intent={report.get('intent')} chars={report.get('chars')}"
    )
    for r in report.get("reasons") or []:
        print(f"  - {r}")
