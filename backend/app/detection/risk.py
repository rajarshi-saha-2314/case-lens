"""Combine rule severity and anomaly score into one 0-100 risk score + priority."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class RiskConfig:
    rule_weight: float = 0.5
    anomaly_weight: float = 0.5
    alert_threshold: float = 30.0
    anomaly_only_threshold: float = 0.75
    priority_bands: tuple[tuple[str, float], ...] = (("HIGH", 60.0), ("MEDIUM", 40.0), ("LOW", 0.0))

    @classmethod
    def from_config(cls, cfg: dict[str, Any] | None) -> RiskConfig:
        cfg = cfg or {}
        bands = cfg.get("priority_bands") or {"HIGH": 60, "MEDIUM": 40, "LOW": 0}
        return cls(
            rule_weight=float(cfg.get("rule_weight", 0.5)),
            anomaly_weight=float(cfg.get("anomaly_weight", 0.5)),
            alert_threshold=float(cfg.get("alert_threshold", 30)),
            anomaly_only_threshold=float(cfg.get("anomaly_only_threshold", 0.75)),
            priority_bands=tuple(sorted(((k, float(v)) for k, v in bands.items()), key=lambda kv: -kv[1])),
        )


def risk_score(rule_score: float, anomaly_score: float, cfg: RiskConfig) -> float:
    total = cfg.rule_weight + cfg.anomaly_weight
    combined = (cfg.rule_weight * rule_score + cfg.anomaly_weight * anomaly_score) / total
    return round(100.0 * min(max(combined, 0.0), 1.0), 2)


def priority(risk: float, cfg: RiskConfig) -> str:
    for name, floor in cfg.priority_bands:
        if risk >= floor:
            return name
    return cfg.priority_bands[-1][0]


def should_alert(risk: float, has_rule_hit: bool, anomaly_score: float, cfg: RiskConfig) -> bool:
    if has_rule_hit:
        return risk >= cfg.alert_threshold
    return anomaly_score >= cfg.anomaly_only_threshold and risk >= cfg.alert_threshold
