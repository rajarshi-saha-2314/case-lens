"""Train / save / load the Isolation Forest anomaly model (joblib artefact committed in the repo)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from app.detection.anomaly.features import FEATURES

ARTIFACT_PATH = Path(__file__).resolve().parent / "artifacts" / "isolation_forest.joblib"


@dataclass
class AnomalyModel:
    forest: IsolationForest
    features: list[str]
    # Raw-score range seen at training time, used to map scores to 0..1.
    raw_min: float
    raw_max: float

    def raw_scores(self, X: pd.DataFrame) -> np.ndarray:
        """Higher = more anomalous (negated sklearn score_samples)."""
        return -self.forest.score_samples(X[self.features].to_numpy())


def train(
    X: pd.DataFrame, seed: int = 42, n_estimators: int = 300, features: list[str] | None = None
) -> AnomalyModel:
    """Unsupervised: fits on the whole account population; labels are never used."""
    cols = list(features or FEATURES)
    forest = IsolationForest(n_estimators=n_estimators, contamination="auto", random_state=seed, n_jobs=1)
    forest.fit(X[cols].to_numpy())
    raw = -forest.score_samples(X[cols].to_numpy())
    return AnomalyModel(forest=forest, features=cols, raw_min=float(raw.min()), raw_max=float(raw.max()))


def save(model: AnomalyModel, path: Path = ARTIFACT_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, path)
    return path


def load(path: Path = ARTIFACT_PATH) -> AnomalyModel:
    return joblib.load(path)
