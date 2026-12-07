"""Rule interface. A rule looks at one account's activity and returns zero or more hits."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, ClassVar

import numpy as np
import pandas as pd

TXN_COLUMNS = [
    "id",
    "account_id",
    "ts",
    "amount",
    "direction",
    "channel",
    "counterparty_name",
    "counterparty_account",
    "memo",
]


@dataclass
class AccountContext:
    account_id: int
    customer_name: str
    txns: pd.DataFrame  # TXN_COLUMNS, sorted by ts

    @property
    def credits(self) -> pd.DataFrame:
        return self.txns[self.txns["direction"] == "credit"]

    @property
    def debits(self) -> pd.DataFrame:
        return self.txns[self.txns["direction"] == "debit"]


@dataclass
class RuleHit:
    rule_id: str
    severity: float  # 0..1
    description: str
    txn_ids: list[int] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)


class Rule(ABC):
    """Subclasses set `rule_id` and implement `evaluate`. Params come from rules.yaml."""

    rule_id: ClassVar[str]

    def __init__(self, **params: Any) -> None:
        self.params = params

    @abstractmethod
    def evaluate(self, ctx: AccountContext) -> list[RuleHit]: ...


def densest_window(times: pd.Series, window: pd.Timedelta) -> tuple[int, int]:
    """Return (start, end) positional indices of the time window holding the most events."""
    if times.empty:
        return 0, 0
    t = times.to_numpy(dtype="datetime64[ns]")
    ends = np.searchsorted(t, t + np.timedelta64(window), side="right")
    counts = ends - np.arange(len(t))
    best = int(np.argmax(counts))
    return best, int(ends[best])
