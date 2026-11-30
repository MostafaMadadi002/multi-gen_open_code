"""Choose which crew to run from --mode or prompt keywords."""

from __future__ import annotations

import re
from typing import Literal

Mode = Literal["coding", "research", "freelance"]

_RESEARCH_HINTS = re.compile(
    r"\b(research|compare|تحقیق|مقایسه|بررسی|survey|trade-?offs?)\b",
    re.I,
)
_FREELANCE_HINTS = re.compile(
    r"\b(freelance|upwork|freelancer|proposal|پیشنهاد|پورتفولیو|portfolio|"
    r"marketing|بازاریابی|bio|cover\s*letter)\b",
    re.I,
)


def detect_mode(prompt: str, explicit: str | None = None) -> Mode:
    if explicit in ("coding", "research", "freelance"):
        return explicit  # type: ignore[return-value]
    if explicit and explicit != "auto":
        raise ValueError(f"Unknown mode: {explicit}. Use coding|research|freelance|auto")

    if _FREELANCE_HINTS.search(prompt):
        return "freelance"
    if _RESEARCH_HINTS.search(prompt):
        return "research"
    return "coding"
