"""Configurable rules engine: loads enabled rules + thresholds + weights from rules.yaml."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from app.detection.rules.base import TXN_COLUMNS, AccountContext, Rule, RuleHit
from app.detection.rules.large_value import LargeValueRule
from app.detection.rules.structuring import StructuringRule
from app.detection.rules.velocity import FanInRule, RapidMovementRule
from app.detection.rules.watchlist import WatchlistRule

DEFAULT_CONFIG = Path(__file__).resolve().parents[1] / "rules.yaml"

REGISTRY: dict[str, type[Rule]] = {
    "structuring": StructuringRule,
    "rapid_movement": RapidMovementRule,
    "fan_in": FanInRule,
    "watchlist": WatchlistRule,
    "large_value": LargeValueRule,
}


class RulesEngine:
    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config
        self.rules: list[Rule] = []
        self.weights: dict[str, float] = {}
        for key, spec in config.get("rules", {}).items():
            if key not in REGISTRY:
                raise ValueError(f"Unknown rule '{key}' in rules config")
            if not spec.get("enabled", True):
                continue
            rule = REGISTRY[key](**(spec.get("params") or {}))
            self.rules.append(rule)
            self.weights[rule.rule_id] = float(spec.get("weight", 1.0))

    @classmethod
    def from_yaml(cls, path: str | Path = DEFAULT_CONFIG) -> RulesEngine:
        with open(path, encoding="utf-8") as f:
            return cls(yaml.safe_load(f))

    def evaluate(self, ctx: AccountContext) -> list[RuleHit]:
        hits: list[RuleHit] = []
        for rule in self.rules:
            hits.extend(rule.evaluate(ctx))
        return hits

    def rule_score(self, hits: Iterable[RuleHit]) -> float:
        """Noisy-OR of weighted severities: 1 - prod(1 - w*s). In [0, 1]; more/stronger hits -> higher."""
        remaining = 1.0
        for h in hits:
            remaining *= 1.0 - min(1.0, self.weights.get(h.rule_id, 1.0) * h.severity)
        return round(1.0 - remaining, 4)

    def evaluate_all(self, contexts: Iterable[AccountContext]) -> dict[int, list[RuleHit]]:
        return {ctx.account_id: self.evaluate(ctx) for ctx in contexts}


def build_contexts(
    transactions: pd.DataFrame, accounts: pd.DataFrame, customers: pd.DataFrame
) -> list[AccountContext]:
    """Group a transactions frame into one AccountContext per account (accounts with no txns included)."""
    names = accounts.merge(
        customers[["id", "full_name"]], left_on="customer_id", right_on="id", suffixes=("", "_cust")
    ).set_index("id")["full_name"]
    txns = transactions[TXN_COLUMNS].copy()
    txns["ts"] = pd.to_datetime(txns["ts"], utc=True)
    txns["amount"] = txns["amount"].astype(float)
    grouped = {aid: g.sort_values("ts").reset_index(drop=True) for aid, g in txns.groupby("account_id")}
    empty = txns.iloc[0:0]
    return [AccountContext(int(aid), str(names[aid]), grouped.get(aid, empty)) for aid in accounts["id"]]
