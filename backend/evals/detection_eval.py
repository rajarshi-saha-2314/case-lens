"""Detection evaluation: rules-only vs anomaly-only vs hybrid ranking against ground-truth labels.

    uv run python -m evals.detection_eval

Writes evals/results/detection.json and evals/results/detection.md. The README's headline numbers come from
the seed-42 dataset (the one the demo runs on); other seeds show the result is not a one-seed fluke.
Ground-truth labels are used ONLY here, to score rankings; detection never reads them.
"""

from __future__ import annotations

import json
import statistics
from datetime import UTC, datetime
from pathlib import Path

from sklearn.metrics import average_precision_score

from app.data_gen.generator import generate
from app.detection.service import run_detection

RESULTS_DIR = Path(__file__).resolve().parent / "results"
SEEDS = [42, 7, 123, 2024, 99]
HEADLINE_SEED = 42
KS = [10, 20, 30, 50]
HEADLINE_K = 20  # the pipeline pre-generates AI case files for the top-20 alerts: one analyst queue
METHODS = ("rules_only", "anomaly_only", "hybrid")


def ranking_metrics(scores: dict[int, float], labels: dict[int, bool]) -> dict:
    ranked = sorted(scores, key=lambda a: (-scores[a], a))
    n_pos = sum(labels.values())
    out: dict = {}
    for k in KS:
        tp = sum(labels[a] for a in ranked[:k])
        out[f"precision@{k}"] = round(tp / k, 4)
        out[f"recall@{k}"] = round(tp / n_pos, 4)
    ids = list(scores)
    out["average_precision"] = round(
        float(average_precision_score([labels[a] for a in ids], [scores[a] for a in ids])), 4
    )
    return out


def alert_set_metrics(alerted: set[int], labels: dict[int, bool]) -> dict:
    tp = sum(labels[a] for a in alerted)
    n_pos = sum(labels.values())
    return {
        "alerts": len(alerted),
        "true_positives": tp,
        "precision": round(tp / len(alerted), 4) if alerted else 0.0,
        "recall": round(tp / n_pos, 4),
    }


def evaluate_seed(seed: int) -> dict:
    ds = generate(seed=seed)
    results, _ = run_detection(ds.frames(), seed=seed)
    labels = ds.labels
    rankings = {
        "rules_only": {r.account_id: r.rule_score for r in results},
        "anomaly_only": {r.account_id: r.anomaly_score for r in results},
        "hybrid": {r.account_id: r.risk_score for r in results},
    }
    return {
        "seed": seed,
        "accounts": len(labels),
        "suspicious_accounts": sum(labels.values()),
        "transactions": len(ds.transactions),
        "ranking": {m: ranking_metrics(s, labels) for m, s in rankings.items()},
        "alert_sets": {
            "rules_only (any rule hit)": alert_set_metrics({r.account_id for r in results if r.hits}, labels),
            "hybrid (risk >= threshold)": alert_set_metrics(
                {r.account_id for r in results if r.alert}, labels
            ),
        },
    }


def rel_improvement(new: float, old: float) -> float:
    return round(100 * (new - old) / old, 1) if old else float("nan")


def main() -> dict:
    per_seed = [evaluate_seed(s) for s in SEEDS]
    head = next(r for r in per_seed if r["seed"] == HEADLINE_SEED)
    key = f"precision@{HEADLINE_K}"
    p_rules, p_hybrid = head["ranking"]["rules_only"][key], head["ranking"]["hybrid"][key]

    mean = {
        m: {
            metric: round(statistics.mean(r["ranking"][m][metric] for r in per_seed), 4)
            for metric in per_seed[0]["ranking"][m]
        }
        for m in METHODS
    }
    summary = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "headline": {
            "seed": HEADLINE_SEED,
            "k": HEADLINE_K,
            "rules_only_precision": p_rules,
            "hybrid_precision": p_hybrid,
            "relative_precision_improvement_pct": rel_improvement(p_hybrid, p_rules),
            "mean_over_seeds_rules_only_precision": mean["rules_only"][key],
            "mean_over_seeds_hybrid_precision": mean["hybrid"][key],
            "mean_over_seeds_relative_improvement_pct": rel_improvement(
                mean["hybrid"][key], mean["rules_only"][key]
            ),
        },
        "mean_over_seeds": mean,
        "per_seed": per_seed,
    }
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / "detection.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (RESULTS_DIR / "detection.md").write_text(to_markdown(summary), encoding="utf-8")
    return summary


def to_markdown(s: dict) -> str:
    h = s["headline"]
    head = next(r for r in s["per_seed"] if r["seed"] == h["seed"])
    lines = [
        "# Detection evaluation",
        "",
        f"_Generated {s['generated_at']} by `evals/detection_eval.py`. Do not edit by hand._",
        "",
        f"Dataset (seed {h['seed']}): {head['accounts']} accounts, {head['transactions']:,} transactions, "
        f"{head['suspicious_accounts']} planted suspicious accounts (ground truth).",
        "",
        f"**Headline:** precision@{h['k']} rules-only **{h['rules_only_precision']:.2f}** -> hybrid "
        f"**{h['hybrid_precision']:.2f}** = **{h['relative_precision_improvement_pct']:+.1f}%** relative "
        f"improvement (seed {h['seed']}). Mean over {len(s['per_seed'])} seeds: "
        f"{h['mean_over_seeds_rules_only_precision']:.2f} -> {h['mean_over_seeds_hybrid_precision']:.2f} "
        f"({h['mean_over_seeds_relative_improvement_pct']:+.1f}%).",
        "",
        f"## Ranking quality, seed {h['seed']}",
        "",
    ]
    metrics = list(head["ranking"]["hybrid"])
    lines += ["| Method | " + " | ".join(metrics) + " |", "|---" * (len(metrics) + 1) + "|"]
    for m in METHODS:
        lines.append(f"| {m} | " + " | ".join(f"{head['ranking'][m][x]:.2f}" for x in metrics) + " |")
    lines += ["", f"## Ranking quality, mean over seeds {[r['seed'] for r in s['per_seed']]}", ""]
    lines += ["| Method | " + " | ".join(metrics) + " |", "|---" * (len(metrics) + 1) + "|"]
    for m in METHODS:
        lines.append(f"| {m} | " + " | ".join(f"{s['mean_over_seeds'][m][x]:.2f}" for x in metrics) + " |")
    lines += [
        "",
        f"## Alert sets, seed {h['seed']}",
        "",
        "| Alert policy | Alerts | True positives | Precision | Recall |",
        "|---|---|---|---|---|",
    ]
    for name, a in head["alert_sets"].items():
        lines.append(
            f"| {name} | {a['alerts']} | {a['true_positives']} | {a['precision']:.2f} | {a['recall']:.2f} |"
        )
    lines += [
        "",
        "## Per seed: precision@" + str(h["k"]),
        "",
        "| Seed | Rules-only | Anomaly-only | Hybrid |",
        "|---|---|---|---|",
    ]
    key = f"precision@{h['k']}"
    for r in s["per_seed"]:
        lines.append(
            f"| {r['seed']} | {r['ranking']['rules_only'][key]:.2f} | "
            f"{r['ranking']['anomaly_only'][key]:.2f} | {r['ranking']['hybrid'][key]:.2f} |"
        )
    lines += [
        "",
        "Method notes: rules-only ranks accounts by the combined rule score (noisy-OR of weighted rule "
        "severities). Anomaly-only ranks by the normalised Isolation Forest score. Hybrid ranks by "
        "`100 * (0.5 * rule_score + 0.5 * anomaly_score)`. Weights were fixed before evaluation, not "
        "fitted to labels. The Isolation Forest is unsupervised and fitted on each seed's account population.",
        "",
        "Honesty notes: the first version of the feature set gave precision@20 0.75 -> 0.75 (+0%) on seed 42. "
        "After error analysis, the feature set (added `round_trip_ratio`, dropped pure size/volume features) and "
        "the alert threshold (50) were chosen using seeds 7, 123, 2024 and 99 only; seed 42 was not used for "
        "those choices. The data is synthetic, so absolute numbers say more about the planted patterns than "
        "about real-world performance. The comparison between methods is the meaningful part.",
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    out = main()
    print(json.dumps(out["headline"], indent=2))
