"""Structuring: several cash deposits just under the reporting threshold inside a short window."""

from __future__ import annotations

import pandas as pd

from app.detection.rules.base import AccountContext, Rule, RuleHit, densest_window


class StructuringRule(Rule):
    rule_id = "STRUCTURING"

    def evaluate(self, ctx: AccountContext) -> list[RuleHit]:
        threshold = float(self.params.get("threshold", 50_000))
        lower = threshold * float(self.params.get("lower_pct", 0.9))
        min_count = int(self.params.get("min_count", 3))
        window = pd.Timedelta(days=int(self.params.get("window_days", 7)))
        channels = self.params.get("channels", ["cash"])

        c = ctx.credits
        near = c[c["channel"].isin(channels) & (c["amount"] >= lower) & (c["amount"] < threshold)]
        if len(near) < min_count:
            return []
        start, end = densest_window(near["ts"], window)
        burst = near.iloc[start:end]
        if len(burst) < min_count:
            return []
        count = len(burst)
        severity = min(1.0, count / (2 * min_count))
        return [
            RuleHit(
                rule_id=self.rule_id,
                severity=round(severity, 3),
                description=(
                    f"{count} cash deposits between INR {lower:,.0f} and {threshold:,.0f} within "
                    f"{window.days} days (total INR {burst['amount'].sum():,.0f})"
                ),
                txn_ids=burst["id"].astype(int).tolist(),
                details={"count": count, "total": float(burst["amount"].sum()), "threshold": threshold},
            )
        ]
