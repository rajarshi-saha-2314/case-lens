"""Score accounts with a trained AnomalyModel -> normalised anomaly score in [0, 1]."""

from __future__ import annotations

import numpy as np
import pandas as pd

from app.detection.anomaly.model import AnomalyModel


def score(model: AnomalyModel, X: pd.DataFrame) -> pd.Series:
    raw = model.raw_scores(X)
    span = max(model.raw_max - model.raw_min, 1e-9)
    norm = np.clip((raw - model.raw_min) / span, 0.0, 1.0)
    return pd.Series(norm, index=X.index, name="anomaly_score")
