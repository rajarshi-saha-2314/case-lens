"""Watchlist screening: fuzzy-match the customer and every counterparty against a sanctions-style list."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from rapidfuzz import fuzz, process, utils

from app.core.config import REPO_ROOT
from app.detection.rules.base import AccountContext, Rule, RuleHit


@dataclass(frozen=True)
class WatchlistEntry:
    entry_id: str
    name: str
    program: str


@lru_cache
def load_watchlist(path: str) -> tuple[list[str], list[WatchlistEntry]]:
    """Returns (searchable names incl. aliases, entry for each searchable name)."""
    p = Path(path)
    if not p.is_absolute():
        p = REPO_ROOT / p
    names: list[str] = []
    entries: list[WatchlistEntry] = []
    with p.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            entry = WatchlistEntry(row["entry_id"], row["name"], row["program"])
            for n in [row["name"], *filter(None, (row.get("aliases") or "").split("|"))]:
                names.append(n.strip())
                entries.append(entry)
    return names, entries


class WatchlistRule(Rule):
    rule_id = "WATCHLIST"

    def evaluate(self, ctx: AccountContext) -> list[RuleHit]:
        names, entries = load_watchlist(
            self.params.get("watchlist_path", "data/watchlists/sample_watchlist.csv")
        )
        threshold = float(self.params.get("match_threshold", 88))
        hits: list[RuleHit] = []

        def match(candidate: str):
            return process.extractOne(
                candidate,
                names,
                scorer=fuzz.token_sort_ratio,
                processor=utils.default_process,
                score_cutoff=threshold,
            )

        if m := match(ctx.customer_name):
            entry = entries[m[2]]
            hits.append(
                RuleHit(
                    rule_id=self.rule_id,
                    severity=round(m[1] / 100, 3),
                    description=(
                        f"Customer name '{ctx.customer_name}' matches watchlist entry {entry.entry_id} "
                        f"'{entry.name}' ({entry.program}, score {m[1]:.0f})"
                    ),
                    details={"subject": "customer", "entry_id": entry.entry_id, "score": m[1]},
                )
            )
        for cp, group in ctx.txns[ctx.txns["counterparty_name"].notna()].groupby("counterparty_name"):
            if m := match(str(cp)):
                entry = entries[m[2]]
                hits.append(
                    RuleHit(
                        rule_id=self.rule_id,
                        severity=round(0.9 * m[1] / 100, 3),
                        description=(
                            f"{len(group)} transaction(s) with counterparty '{cp}' matching watchlist entry "
                            f"{entry.entry_id} '{entry.name}' ({entry.program}, score {m[1]:.0f})"
                        ),
                        txn_ids=group["id"].astype(int).tolist(),
                        details={"subject": "counterparty", "entry_id": entry.entry_id, "score": m[1]},
                    )
                )
        return hits
