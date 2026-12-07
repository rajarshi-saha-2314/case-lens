"""Large-value transactions: any single transfer or cash movement above a configured amount."""

from __future__ import annotations

import math

from app.detection.rules.base import AccountContext, Rule, RuleHit


class LargeValueRule(Rule):
    rule_id = "LARGE_VALUE"

    def evaluate(self, ctx: AccountContext) -> list[RuleHit]:
        any_limit = float(self.params.get("any_channel_threshold", 1_000_000))
        cash_limit = float(self.params.get("cash_threshold", 200_000))
        t = ctx.txns
        big = t[(t["amount"] >= any_limit) | ((t["channel"] == "cash") & (t["amount"] >= cash_limit))]
        if big.empty:
            return []
        largest = float(big["amount"].max())
        # 0.4 at the threshold, rising slowly with size, capped at 0.8 (size alone is weak evidence).
        severity = min(0.8, 0.4 + 0.1 * math.log2(largest / any_limit + 1))
        return [
            RuleHit(
                rule_id=self.rule_id,
                severity=round(severity, 3),
                description=f"{len(big)} transaction(s) at or above INR {any_limit:,.0f} (largest INR {largest:,.0f})",
                txn_ids=big["id"].astype(int).tolist(),
                details={"count": len(big), "largest": largest},
            )
        ]
