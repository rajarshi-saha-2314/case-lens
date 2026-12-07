import pytest

from app.detection.risk import RiskConfig, priority, risk_score, should_alert

CFG = RiskConfig.from_config(
    {
        "rule_weight": 0.5,
        "anomaly_weight": 0.5,
        "alert_threshold": 50,
        "anomaly_only_threshold": 0.75,
        "priority_bands": {"HIGH": 60, "MEDIUM": 40, "LOW": 0},
    }
)


@pytest.mark.parametrize(("rule", "anom", "expected"), [(0, 0, 0), (1, 1, 100), (1, 0, 50), (0.6, 0.8, 70)])
def test_risk_score_is_weighted_average_on_0_100(rule, anom, expected):
    assert risk_score(rule, anom, CFG) == pytest.approx(expected)


def test_weights_change_the_balance():
    rules_heavy = RiskConfig(rule_weight=0.8, anomaly_weight=0.2)
    assert risk_score(1.0, 0.0, rules_heavy) == pytest.approx(80)


def test_priority_bands():
    assert [priority(x, CFG) for x in (85, 60, 59.9, 40, 10)] == ["HIGH", "HIGH", "MEDIUM", "MEDIUM", "LOW"]


def test_alert_policy():
    assert should_alert(55, True, 0.3, CFG)
    assert not should_alert(45, True, 0.3, CFG)  # rule hit but low combined risk
    assert should_alert(55, False, 0.9, CFG)  # anomaly-only alert
    assert not should_alert(55, False, 0.6, CFG)  # no rule hit, anomaly not extreme
