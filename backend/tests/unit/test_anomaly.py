import numpy as np
import pytest

from app.data_gen.generator import generate
from app.detection.anomaly import model as M
from app.detection.anomaly.features import FEATURES, account_features, build_feature_frame
from app.detection.anomaly.scorer import score
from app.detection.rules.engine import build_contexts
from tests.unit.rule_helpers import ctx, txn


@pytest.fixture(scope="module")
def population():
    ds = generate(seed=42)
    f = ds.frames()
    X = build_feature_frame(build_contexts(f["transactions"], f["accounts"], f["customers"]))
    return ds, X


def test_pass_through_and_round_trip_features():
    mule = ctx(
        [txn(1, 500_000, channel="imps", hours=0, cp="A"), txn(2, 490_000, "debit", "imps", hours=5, cp="B")]
    )
    assert account_features(mule, 60)["fast_pass_through"] == pytest.approx(0.98)
    rt = ctx(
        [
            txn(1, 1_000_000, "debit", "rtgs", hours=0, cp="Alpha Ltd"),
            txn(2, 1_010_000, "credit", "rtgs", hours=72, cp="Beta LLP"),
        ]
    )
    assert account_features(rt, 60)["round_trip_ratio"] == 1.0
    same_party = ctx(
        [
            txn(1, 1_000_000, "debit", "rtgs", hours=0, cp="Alpha Ltd"),
            txn(2, 1_000_000, "credit", "rtgs", hours=72, cp="Alpha Ltd"),
        ]
    )  # refund, not round trip
    assert account_features(same_party, 60)["round_trip_ratio"] == 0.0


def test_feature_frame_shape(population):
    ds, X = population
    assert len(X) == len(ds.accounts)
    assert set(FEATURES) <= set(X.columns)
    assert not X[FEATURES].isna().any().any()


def test_scores_normalised_and_model_roundtrip(population, tmp_path):
    _, X = population
    model = M.train(X, seed=42)
    s = score(model, X)
    assert s.between(0, 1).all()
    path = M.save(model, tmp_path / "m.joblib")
    np.testing.assert_allclose(score(M.load(path), X), s)


def test_anomaly_model_separates_planted_patterns(population):
    """Sanity check (labels used only to assert): suspicious accounts score higher on average."""
    ds, X = population
    s = score(M.train(X, seed=42), X)
    sus = [a for a, y in ds.labels.items() if y]
    normal = [a for a, y in ds.labels.items() if not y]
    assert s[sus].mean() > s[normal].mean() + 0.2


def test_committed_artifact_matches_feature_set():
    assert M.load().features == FEATURES
