# Detection evaluation

_Generated 2026-12-07T19:42:30+00:00 by `evals/detection_eval.py`. Do not edit by hand._

Dataset (seed 42): 600 accounts, 51,429 transactions, 23 planted suspicious accounts (ground truth).

**Headline:** precision@20 rules-only **0.75** -> hybrid **0.85** = **+13.3%** relative improvement (seed 42). Mean over 5 seeds: 0.72 -> 0.86 (+19.4%).

## Ranking quality, seed 42

| Method | precision@10 | recall@10 | precision@20 | recall@20 | precision@30 | recall@30 | precision@50 | recall@50 | average_precision |
|---|---|---|---|---|---|---|---|---|---|
| rules_only | 0.70 | 0.30 | 0.75 | 0.65 | 0.57 | 0.74 | 0.46 | 1.00 | 0.66 |
| anomaly_only | 1.00 | 0.43 | 0.90 | 0.78 | 0.70 | 0.91 | 0.46 | 1.00 | 0.91 |
| hybrid | 1.00 | 0.43 | 0.85 | 0.74 | 0.67 | 0.87 | 0.46 | 1.00 | 0.90 |

## Ranking quality, mean over seeds [42, 7, 123, 2024, 99]

| Method | precision@10 | recall@10 | precision@20 | recall@20 | precision@30 | recall@30 | precision@50 | recall@50 | average_precision |
|---|---|---|---|---|---|---|---|---|---|
| rules_only | 0.70 | 0.30 | 0.72 | 0.63 | 0.55 | 0.72 | 0.46 | 0.99 | 0.64 |
| anomaly_only | 0.98 | 0.43 | 0.83 | 0.72 | 0.73 | 0.95 | 0.46 | 1.00 | 0.90 |
| hybrid | 0.98 | 0.43 | 0.86 | 0.75 | 0.65 | 0.84 | 0.46 | 1.00 | 0.89 |

## Alert sets, seed 42

| Alert policy | Alerts | True positives | Precision | Recall |
|---|---|---|---|---|
| rules_only (any rule hit) | 50 | 23 | 0.46 | 1.00 |
| hybrid (risk >= threshold) | 45 | 23 | 0.51 | 1.00 |

## Per seed: precision@20

| Seed | Rules-only | Anomaly-only | Hybrid |
|---|---|---|---|
| 42 | 0.75 | 0.90 | 0.85 |
| 7 | 0.70 | 0.85 | 0.90 |
| 123 | 0.70 | 0.80 | 0.80 |
| 2024 | 0.70 | 0.90 | 0.85 |
| 99 | 0.75 | 0.70 | 0.90 |

Method notes: rules-only ranks accounts by the combined rule score (noisy-OR of weighted rule severities). Anomaly-only ranks by the normalised Isolation Forest score. Hybrid ranks by `100 * (0.5 * rule_score + 0.5 * anomaly_score)`. Weights were fixed before evaluation, not fitted to labels. The Isolation Forest is unsupervised and fitted on each seed's account population.

Honesty notes: the first version of the feature set gave precision@20 0.75 -> 0.75 (+0%) on seed 42. After error analysis, the feature set (added `round_trip_ratio`, dropped pure size/volume features) and the alert threshold (50) were chosen using seeds 7, 123, 2024 and 99 only; seed 42 was not used for those choices. The data is synthetic, so absolute numbers say more about the planted patterns than about real-world performance. The comparison between methods is the meaningful part.
