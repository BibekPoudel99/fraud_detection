# Model Deployment Manifest — random-forest-v1.0.0

## 1. Deployment identity

| Field | Value |
|---|---|
| Model version | `random-forest-v1.0.0` |
| Algorithm | RandomForestClassifier |
| Deployment status | Development deployment |
| Artifact | `models/random_forest_v1.0.0.joblib` |
| Feature schema | `1.0.0` |
| Feature count | 12 |
| Artifact SHA-256 | `f3cf59940a5827823008d2f8ab8300c97e9e8c06704e3ad522a680a9ce0b779d` |

The artifact hash was independently calculated inside the running inference
container and on the repository artifact. Both values matched.

## 2. Runtime decision configuration

| Setting | Value |
|---|---:|
| Embedded training threshold | 0.7199605876769428 |
| Runtime REVIEW threshold | 0.50 |
| Runtime HIGH_RISK threshold | 0.90 |

The embedded training threshold was selected using validation F1.
The inference API currently uses the two runtime thresholds to assign
APPROVE, REVIEW, and HIGH_RISK tiers.

These are development settings, not approved production operating thresholds.

## 3. Feature schema

The deployed artifact expects exactly these 12 features:

1. `type_is_transfer`
2. `log_amount`
3. `log_orig_balance_before`
4. `amount_to_orig_balance`
5. `orig_balance_zero`
6. `orig_drained`
7. `orig_balance_error`
8. `dest_balance_error`
9. `dest_old_balance_zero`
10. `dest_new_balance_zero`
11. `dest_inbound_transfer_count_24h`
12. `dest_has_prior_inbound_transfer`

Feature schema version: `1.0.0`.

## 4. Training configuration

- Estimator: RandomForestClassifier
- Number of trees: 50
- Maximum depth: 16
- Maximum features: sqrt
- Minimum samples per leaf: 2
- Maximum samples per tree: 0.1
- Class weighting: balanced_subsample
- Random state: 42
- Jobs: 2

## 5. Evaluation references

Detailed results are maintained separately:

- `docs/results/model_evaluation_and_limitations_v1.0.0.md`
- `docs/results/random_forest_test_evaluation_v1.0.0.json`
- `docs/results/random_forest_replay_evaluation_v1.0.0.json`

The deployed 12-feature baseline achieved the following reported results:

| Partition | Average precision | Precision | Recall | F1 |
|---|---:|---:|---:|---:|
| Validation | 1.000000 | 1.000000 | 1.000000 | 1.000000 |
| Test | 0.999992 | 1.000000 | 0.995185 | 0.997586 |

These unusually strong results require cautious interpretation.

## 6. Separate replay candidate

The eight-feature balance-ablation model was evaluated separately using
the chronological replay partition.

It is not the deployed artifact and is not registered under
`random-forest-v1.0.0`.

Its replay results and selection limitations are documented in the
model evaluation report.

## 7. Scope and limitations

- The model is developed using the PaySim simulator dataset.
- Fraud labels are available only for TRANSFER and CASH_OUT transactions.
- The project focuses on account-takeover transfer-then-cash-out patterns.
- Simulator-specific balance behavior may create unusually predictive
  patterns that do not generalize to real financial systems.
- High offline metrics do not establish real-world fraud detection accuracy.
- No production throughput, sub-millisecond latency, or SLA claims are made.
- NEPSE market anomaly analysis does not use this PaySim model.

## 8. Reproducibility and integrity

The deployed artifact and repository artifact were checked using SHA-256.

Verified digest:

`f3cf59940a5827823008d2f8ab8300c97e9e8c06704e3ad522a680a9ce0b779d`

Model version registration is append-only. A future model candidate must
receive a separate version and matching metadata rather than silently
overwriting this registration.

## 9. Deployment status

This manifest describes the development deployment verified on
2026-12-13.

Any future artifact, feature schema, model version, or runtime threshold
change must be documented as a new deployment record or versioned update.
