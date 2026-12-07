import copy

import pytest

from app.detection.rules.engine import RulesEngine
from app.detection.rules.large_value import LargeValueRule
from app.detection.rules.structuring import StructuringRule
from app.detection.rules.velocity import FanInRule, RapidMovementRule
from app.detection.rules.watchlist import WatchlistRule
from tests.unit.rule_helpers import ctx, txn

DAY = 24.0


# ---------------------------------------------------------------- structuring
def test_structuring_flags_repeated_deposits_just_under_threshold():
    rows = [txn(i, 49_000, hours=i * DAY) for i in range(1, 6)]
    hits = StructuringRule(threshold=50_000, min_count=3, window_days=7).evaluate(ctx(rows))
    assert len(hits) == 1 and hits[0].rule_id == "STRUCTURING"
    assert sorted(hits[0].txn_ids) == [1, 2, 3, 4, 5]
    assert hits[0].severity > 0.5


@pytest.mark.parametrize(
    "rows",
    [
        [txn(i, 30_000, hours=i * DAY) for i in range(1, 6)],  # too small
        [txn(i, 55_000, hours=i * DAY) for i in range(1, 6)],  # above threshold
        [txn(i, 49_000, hours=i * 10 * DAY) for i in range(1, 6)],  # spread out over 50 days
        [txn(i, 49_000, channel="neft", hours=i * DAY) for i in range(1, 6)],  # not cash
    ],
)
def test_structuring_negative(rows):
    assert StructuringRule(threshold=50_000, min_count=3, window_days=7).evaluate(ctx(rows)) == []


# ---------------------------------------------------------------- rapid movement
def test_rapid_movement_flags_pass_through():
    rows = [
        txn(1, 500_000, channel="imps", hours=0),
        txn(2, 240_000, "debit", "imps", hours=3),
        txn(3, 230_000, "debit", "upi", hours=6),
    ]
    hits = RapidMovementRule(min_inflow=100_000, pass_through_ratio=0.8, window_hours=48).evaluate(ctx(rows))
    assert len(hits) == 1 and set(hits[0].txn_ids) == {1, 2, 3}
    assert hits[0].details["episodes"][0]["outflow"] == 470_000


def test_rapid_movement_ignores_funds_that_stay_or_leave_slowly():
    stays = [txn(1, 500_000, channel="neft", hours=0), txn(2, 50_000, "debit", "upi", hours=5)]
    slow = [txn(1, 500_000, channel="neft", hours=0), txn(2, 490_000, "debit", "neft", hours=10 * DAY)]
    rule = RapidMovementRule(min_inflow=100_000, pass_through_ratio=0.8, window_hours=48)
    assert rule.evaluate(ctx(stays)) == []
    assert rule.evaluate(ctx(slow)) == []


# ---------------------------------------------------------------- fan-in
def test_fan_in_flags_many_distinct_depositors():
    rows = [txn(i, 15_000, hours=i * 5, cp=f"Depositor {i}") for i in range(1, 13)]
    hits = FanInRule(min_amount=5_000, min_distinct=8, window_days=7).evaluate(ctx(rows))
    assert len(hits) == 1 and hits[0].details["distinct_counterparties"] == 12


def test_fan_in_negative_same_payer_or_small_amounts():
    same = [txn(i, 15_000, hours=i * 5, cp="Employer Ltd") for i in range(1, 13)]
    small = [txn(i, 500, channel="upi", hours=i * 5, cp=f"Shopper {i}") for i in range(1, 13)]
    rule = FanInRule(min_amount=5_000, min_distinct=8, window_days=7)
    assert rule.evaluate(ctx(same)) == []
    assert rule.evaluate(ctx(small)) == []


# ---------------------------------------------------------------- watchlist
def test_watchlist_matches_customer_name_with_typo():
    hits = WatchlistRule(match_threshold=88).evaluate(ctx([txn(1, 1000)], name="Zorin Malakkar"))
    assert len(hits) == 1 and hits[0].details["entry_id"] == "WL-002"


def test_watchlist_matches_counterparty_alias():
    rows = [txn(1, 900_000, "debit", "wire", cp="Kestrel Offshore Holdings Ltd"), txn(2, 100, cp="Some Shop")]
    hits = WatchlistRule(match_threshold=88).evaluate(ctx(rows))
    assert len(hits) == 1 and hits[0].details["subject"] == "counterparty" and hits[0].txn_ids == [1]


def test_watchlist_no_match_for_unrelated_names():
    rows = [txn(1, 1000, cp="FreshMart Grocers"), txn(2, 2000, cp="Priya Sharma")]
    assert WatchlistRule(match_threshold=88).evaluate(ctx(rows, name="Aarav Mehta")) == []


# ---------------------------------------------------------------- large value
def test_large_value_flags_big_transfer_and_big_cash():
    rows = [
        txn(1, 2_500_000, "debit", "rtgs"),
        txn(2, 250_000, channel="cash"),
        txn(3, 90_000, channel="neft"),
    ]
    hits = LargeValueRule(any_channel_threshold=1_000_000, cash_threshold=200_000).evaluate(ctx(rows))
    assert len(hits) == 1 and sorted(hits[0].txn_ids) == [1, 2]
    assert 0.4 <= hits[0].severity <= 0.8


def test_large_value_negative():
    rows = [txn(1, 900_000, "debit", "rtgs"), txn(2, 150_000, channel="cash")]
    assert LargeValueRule(any_channel_threshold=1_000_000, cash_threshold=200_000).evaluate(ctx(rows)) == []


# ---------------------------------------------------------------- engine
def test_engine_loads_yaml_and_runs_all_enabled_rules():
    engine = RulesEngine.from_yaml()
    assert {r.rule_id for r in engine.rules} == {
        "STRUCTURING",
        "RAPID_MOVEMENT",
        "FAN_IN",
        "WATCHLIST",
        "LARGE_VALUE",
    }
    rows = [txn(i, 49_000, hours=i * DAY) for i in range(1, 6)]
    hits = engine.evaluate(ctx(rows, name="Teodor Vashenko"))
    assert {h.rule_id for h in hits} == {"STRUCTURING", "WATCHLIST"}
    assert 0 < engine.rule_score(hits) <= 1
    assert engine.rule_score(hits) > engine.rule_score(hits[:1])  # more evidence -> higher score


def test_engine_respects_enabled_flag_and_thresholds():
    base = RulesEngine.from_yaml().config
    cfg = copy.deepcopy(base)
    cfg["rules"]["watchlist"]["enabled"] = False
    cfg["rules"]["structuring"]["params"]["min_count"] = 10
    engine = RulesEngine(cfg)
    assert "WATCHLIST" not in {r.rule_id for r in engine.rules}
    rows = [txn(i, 49_000, hours=i * DAY) for i in range(1, 6)]
    assert engine.evaluate(ctx(rows, name="Teodor Vashenko")) == []


def test_engine_rejects_unknown_rule():
    with pytest.raises(ValueError):
        RulesEngine({"rules": {"magic": {"enabled": True}}})
