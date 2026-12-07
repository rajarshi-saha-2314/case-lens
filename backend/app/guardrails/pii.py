"""PII masking before any LLM call.

Known identifiers (customer name, account number, phone, email, every counterparty name) are replaced by
consistent tokens (CUSTOMER_1, ACCT_1, PARTY_3, ...). Regexes catch identifier-shaped strings that were not
registered. The token -> value mapping stays on the server (Case.pii_map) and is used to unmask the AI
output for the analyst.
"""

from __future__ import annotations

import json
import re
from typing import Any

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+'-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?:\+91[\s-]?)?\b[6-9]\d{9}\b")
ACCOUNT_RE = re.compile(r"\b(?:EXT|INTL)?\d{10,18}\b")
TOKEN_RE = re.compile(r"\b(?:CUSTOMER|ACCT|PARTY|PHONE|EMAIL)_\d+\b")


class PIIMasker:
    def __init__(self) -> None:
        self._to_token: dict[str, str] = {}
        self._counters: dict[str, int] = {}

    # ---------------------------------------------------------------- registration
    def register(self, value: str | None, kind: str) -> str | None:
        """kind: CUSTOMER | ACCT | PARTY | PHONE | EMAIL. Returns the token (stable for the same value)."""
        if value is None or not str(value).strip():
            return value
        value = str(value).strip()
        if value in self._to_token:
            return self._to_token[value]
        self._counters[kind] = self._counters.get(kind, 0) + 1
        token = f"{kind}_{self._counters[kind]}"
        self._to_token[value] = token
        return token

    @property
    def mapping(self) -> dict[str, str]:
        """token -> original value (server-side only)."""
        return {t: v for v, t in self._to_token.items()}

    # ---------------------------------------------------------------- masking
    def mask_text(self, text: str) -> str:
        # Longest values first so "Kestrel Offshore Holdings Ltd" wins over a shorter overlapping value.
        for value in sorted(self._to_token, key=len, reverse=True):
            if value in text:
                text = text.replace(value, self._to_token[value])
        text = EMAIL_RE.sub(lambda m: self.register(m.group(0), "EMAIL"), text)
        text = PHONE_RE.sub(lambda m: self.register(m.group(0), "PHONE"), text)
        text = ACCOUNT_RE.sub(lambda m: self.register(m.group(0), "ACCT"), text)
        return text

    def mask_obj(self, obj: Any) -> Any:
        if isinstance(obj, str):
            return self.mask_text(obj)
        if isinstance(obj, dict):
            return {k: self.mask_obj(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [self.mask_obj(v) for v in obj]
        return obj

    def find_leaks(self, payload: Any) -> list[str]:
        """Registered raw values still present in an outgoing payload (should always be empty)."""
        blob = json.dumps(payload, default=str)
        return [v for v in self._to_token if v in blob]


def unmask(obj: Any, mapping: dict[str, str]) -> Any:
    """Replace tokens with real values for display to an authorised analyst."""
    if isinstance(obj, str):
        return TOKEN_RE.sub(lambda m: mapping.get(m.group(0), m.group(0)), obj)
    if isinstance(obj, dict):
        return {k: unmask(v, mapping) for k, v in obj.items()}
    if isinstance(obj, list):
        return [unmask(v, mapping) for v in obj]
    return obj
