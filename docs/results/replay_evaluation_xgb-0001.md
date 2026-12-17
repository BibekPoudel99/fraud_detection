# Replay-pool evaluation of xgb-0001 (S1-24)

Run: 2026-12-16T13:40:55.936900+00:00 | git `085e62a431` | script modified since commit: False | seed 42

Thresholds are the frozen artifact values; nothing was re-tuned. Denominator: scored rows (`TRANSFER` + `CASH_OUT`). Definitions: docstring of `scripts/evaluate_replay_pool.py`.

## Observations (mechanical)

- Replay pool: 321,870 rows, 133,794 scored, 2,764 fraud; base rate 0.02066 over scored rows (0.00859 over all rows).
- PR-AUC 1.0000 (95% interval 1.0000 to 1.0000).
- At REVIEW: recall 0.9801, precision 1.0000, 55 missed frauds, 0 false positives.
- At HIGH_RISK: recall 0.9273, precision 1.0000.

## Confusion matrices

| row | tp | fp | fn | tn | precision | recall | f1 | flagged_per_1000 |
|---|---|---|---|---|---|---|---|---|
| xgb-0001 flag at REVIEW (replay) | 2,709 | 0 | 55 | 131,030 | 1.0000 | 0.9801 | 0.9900 | 20.25 |
| xgb-0001 flag at HIGH_RISK (replay) | 2,563 | 0 | 201 | 131,030 | 1.0000 | 0.9273 | 0.9623 | 19.16 |
| R1 isFlaggedFraud=1 | 10 | 0 | 2,754 | 131,030 | 1.0000 | 0.0036 | 0.0072 | 0.07 |
| R2 drained | 2,682 | 63,392 | 82 | 67,638 | 0.0406 | 0.9703 | 0.0779 | 493.85 |
| R3 drained & amount>200,000 | 1,792 | 29,674 | 972 | 101,356 | 0.0570 | 0.6483 | 0.1047 | 235.18 |

## Same thresholds on the earlier splits (recall is the comparable column)

| split | base_rate | recall@review | precision@review | flagged_per_1000@review |
|---|---|---|---|---|
| validation | 0.00134 | 0.9842 | 1.0000 | 1.32 |
| test | 0.00454 | 0.9839 | 1.0000 | 4.47 |
| replay | 0.02066 | 0.9801 | 1.0000 | 20.25 |

## Risk tiers

| tier | rows | share_of_rows | fraud | share_of_all_fraud | fraud_rate_in_tier |
|---|---|---|---|---|---|
| APPROVE | 131,085 | 0.9798 | 55 | 0.0199 | 0.0004 |
| REVIEW | 146 | 0.0011 | 146 | 0.0528 | 1.0000 |
| HIGH_RISK | 2,563 | 0.0192 | 2,563 | 0.9273 | 1.0000 |

Recall at REVIEW by type: CASH_OUT 0.9645, TRANSFER 0.9957

## Approximate bootstrap intervals (200 resamples of rows, percentile [2.5, 97.5])

| quantity | low | high |
|---|---|---|
| pr_auc | 1.0000 | 1.0000 |
| precision_review | 1.0000 | 1.0000 |
| recall_review | 0.9757 | 0.9861 |
| precision_high_risk | 1.0000 | 1.0000 |
| recall_high_risk | 0.9166 | 0.9361 |

## Live pipeline versus offline scores

1245 stored `paysim:<row>` predictions compared; maximum absolute difference 0.0; tier mismatches 0.

## Interpretation

At the frozen artifact thresholds, `xgb-0001` flagged 2,709 of 2,764 replay fraud records at the REVIEW threshold (98.01% recall) and 2,563 at HIGH_RISK (92.73% recall), with no false positives in this replay pool. These are descriptive results for the held-out synthetic PaySim replay partition; its 2.066% scored-row fraud base rate is substantially higher than the test split's 0.454%. The result is not evidence of performance on Nepalese payment traffic, and it does not replace the test-split model comparison or a real-world evaluation.
