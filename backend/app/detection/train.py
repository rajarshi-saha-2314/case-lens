"""Train the Isolation Forest on the seed-42 synthetic population and save the committed artefact.

uv run python -m app.detection.train
"""

from app.data_gen.generator import generate
from app.detection.anomaly import model as anomaly_model
from app.detection.anomaly.features import build_feature_frame
from app.detection.rules.engine import build_contexts


def main(seed: int = 42) -> None:
    f = generate(seed=seed).frames()
    X = build_feature_frame(build_contexts(f["transactions"], f["accounts"], f["customers"]))
    path = anomaly_model.save(anomaly_model.train(X, seed=seed))
    print(f"Saved Isolation Forest ({len(X)} accounts, {len(anomaly_model.FEATURES)} features) -> {path}")


if __name__ == "__main__":
    main()
