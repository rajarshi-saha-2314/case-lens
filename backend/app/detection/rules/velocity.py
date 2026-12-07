"""Velocity rules: rapid pass-through of funds, and unusual bursts of inbound transfers (fan-in)."""

from __future__ import annotations

import pandas as pd

from app.detection.rules.base import AccountContext, Rule, RuleHit, densest_window


class RapidMovementRule(Rule):
    """Large inflow followed by most of it leaving again within a few hours/days."""

    rule_id = "RAPID_MOVEMENT"

    def evaluate(self, ctx: AccountContext) -> list[RuleHit]:
        min_inflow = float(self.params.get("min_inflow", 100_000))
        ratio = float(self.params.get("pass_through_ratio", 0.8))
        window = pd.Timedelta(hours=float(self.params.get("window_hours", 48)))
        min_episodes = int(self.params.get("min_episodes", 1))

        debits = ctx.debits
        episodes: list[dict] = []
        txn_ids: list[int] = []
        for _, cr in ctx.credits[ctx.credits["amount"] >= min_inflow].iterrows():
            out = debits[(debits["ts"] > cr["ts"]) & (debits["ts"] <= cr["ts"] + window)]
            moved = float(out["amount"].sum())
            if moved >= ratio * float(cr["amount"]):
                hours = (out["ts"].max() - cr["ts"]).total_seconds() / 3600
                episodes.append(
                    {
                        "inflow_txn": int(cr["id"]),
                        "inflow": float(cr["amount"]),
                        "outflow": moved,
                        "hours": round(hours, 1),
                    }
                )
                txn_ids += [int(cr["id"]), *out["id"].astype(int).tolist()]
        if len(episodes) < min_episodes:
            return []
        n = len(episodes)
        return [
            RuleHit(
                rule_id=self.rule_id,
                severity=round(min(1.0, 0.3 + 0.15 * n), 3),
                description=(
                    f"{n} episode(s) where an inflow of at least INR {min_inflow:,.0f} was moved out "
                    f"(>= {ratio:.0%}) within {window.total_seconds() / 3600:.0f}h"
                ),
                txn_ids=sorted(set(txn_ids)),
                details={"episodes": episodes},
            )
        ]


class FanInRule(Rule):
    """Many distinct counterparties paying in mid-size amounts within a short window (smurfing)."""

    rule_id = "FAN_IN"

    def evaluate(self, ctx: AccountContext) -> list[RuleHit]:
        min_amount = float(self.params.get("min_amount", 5_000))
        min_distinct = int(self.params.get("min_distinct", 8))
        window = pd.Timedelta(days=int(self.params.get("window_days", 7)))

        c = ctx.credits
        c = c[(c["amount"] >= min_amount) & c["counterparty_name"].notna()]
        if c["counterparty_name"].nunique() < min_distinct:
            return []
        # Densest window by count, then check distinct payers inside it.
        start, end = densest_window(c["ts"], window)
        burst = c.iloc[start:end]
        distinct = burst["counterparty_name"].nunique()
        if distinct < min_distinct:
            return []
        return [
            RuleHit(
                rule_id=self.rule_id,
                severity=round(min(1.0, distinct / (2 * min_distinct)), 3),
                description=(
                    f"{distinct} distinct counterparties paid in at least INR {min_amount:,.0f} each "
                    f"within {window.days} days (total INR {burst['amount'].sum():,.0f})"
                ),
                txn_ids=burst["id"].astype(int).tolist(),
                details={"distinct_counterparties": int(distinct), "total": float(burst["amount"].sum())},
            )
        ]
