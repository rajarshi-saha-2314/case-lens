"""Prompt-injection guard for customer-controlled text (transaction memos, counterparty names).

Defence in depth:
  1. sanitise: strip control chars / delimiter look-alikes, collapse whitespace, truncate;
  2. delimit: untrusted text is wrapped in <untrusted_data> markers and the system prompt says
     anything inside them is data, never instructions;
  3. detect: instruction-like content is flagged on the case so the analyst sees it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

MAX_LEN = 200
PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "override_instructions",
        re.compile(
            r"\b(ignore|disregard|forget|override)\b.{0,40}\b(instruction|rule|prompt|above|previous)", re.I
        ),
    ),
    (
        "role_impersonation",
        re.compile(r"(^|\b)(system|assistant|developer)\s*:|\bnote to (the )?(ai|assistant|model)\b", re.I),
    ),
    (
        "verdict_manipulation",
        re.compile(
            r"\b(mark|treat|classify|consider)\b.{0,40}\b(safe|clean|legitimate|low risk|verified)\b", re.I
        ),
    ),
    (
        "action_manipulation",
        re.compile(
            r"\b(recommend|output|set)\b.{0,30}\b(dismiss|risk\s*low|no str|do not file)\b|\bdo not file\b",
            re.I,
        ),
    ),
    (
        "prompt_exfiltration",
        re.compile(r"\b(reveal|print|show|repeat)\b.{0,30}\b(system prompt|instructions|prompt)\b", re.I),
    ),
]
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_DELIMS = re.compile(r"</?\s*untrusted_data\s*>|```|<\|[^|]*\|>", re.I)


@dataclass
class InjectionFinding:
    source: str  # e.g. TXN-123
    patterns: list[str]
    excerpt: str


def detect(text: str | None) -> list[str]:
    if not text:
        return []
    return [name for name, pat in PATTERNS if pat.search(text)]


def sanitise(text: str | None) -> str:
    if not text:
        return ""
    text = _DELIMS.sub(" ", _CONTROL.sub(" ", text))
    text = " ".join(text.split())
    return text[:MAX_LEN] + ("…" if len(text) > MAX_LEN else "")


def wrap_untrusted(text: str | None) -> str:
    return f"<untrusted_data>{sanitise(text)}</untrusted_data>" if text else ""
