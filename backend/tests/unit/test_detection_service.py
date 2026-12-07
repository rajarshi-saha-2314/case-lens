from sklearn.metrics import average_precision_score

from app.data_gen.generator import generate
from app.detection.service import run_detection


def test_hybrid_ranks_better_than_rules_alone_on_held_out_seed():
    ds = generate(seed=42)
    results, _ = run_detection(ds.frames(), seed=42)
    y = [ds.labels[r.account_id] for r in results]
    ap_rules = average_precision_score(y, [r.rule_score for r in results])
    ap_hybrid = average_precision_score(y, [r.risk_score for r in results])
    assert ap_hybrid > ap_rules
    assert results == sorted(results, key=lambda r: (-r.risk_score, r.account_id))
    alerted = [r for r in results if r.alert]
    assert alerted and all(r.risk_score >= 50 for r in alerted)
    assert all(0 <= r.risk_score <= 100 for r in results)
