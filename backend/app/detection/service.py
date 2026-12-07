"""End-to-end detection over an account population: rules + anomaly model -> ranked risk results.

Pure (no DB): used by the pipeline (on DB data) and by evals (on generated data), so both measure the
exact same code path.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from app.detection.anomaly import model as anomaly_model
from app.detection.anomaly.features import build_feature_frame
from app.detection.anomaly.scorer import score as anomaly_score
from app.detection.risk import RiskConfig, priority, risk_score, should_alert
from app.detection.rules.base import RuleHit
from app.detection.rules.engine import RulesEngine, build_contexts


@dataclass
class AccountRisk:
    account_id: int
    rule_score: float
    anomaly_score: float
    risk_score: float
    priority: str
    alert: bool
    hits: list[RuleHit] = field(default_factory=list)
    features: dict[str, float] = field(default_factory=dict)


def run_detection(
    frames: dict[str, pd.DataFrame],
    engine: RulesEngine | None = None,
    model: anomaly_model.AnomalyModel | None = None,
    days: int = 60,
    seed: int = 42,
) -> tuple[list[AccountRisk], anomaly_model.AnomalyModel]:
    """Returns results sorted by risk (desc) and the anomaly model used (trained here if not given)."""
    engine = engine or RulesEngine.from_yaml()
    cfg = RiskConfig.from_config(engine.config.get("risk"))
    contexts = build_contexts(frames["transactions"], frames["accounts"], frames["customers"])
    hits = engine.evaluate_all(contexts)
    X = build_feature_frame(contexts, days=days)
    model = model or anomaly_model.train(X, seed=seed)
    anom = anomaly_score(model, X)

    results = []
    for aid in X.index:
        rs = engine.rule_score(hits[aid])
        a = float(anom[aid])
        risk = risk_score(rs, a, cfg)
        results.append(
            AccountRisk(
                account_id=int(aid),
                rule_score=rs,
                anomaly_score=round(a, 4),
                risk_score=risk,
                priority=priority(risk, cfg),
                alert=should_alert(risk, bool(hits[aid]), a, cfg),
                hits=hits[aid],
                features={k: round(float(v), 4) for k, v in X.loc[aid].items()},
            )
        )
    results.sort(key=lambda r: (-r.risk_score, r.account_id))
    return results, model
