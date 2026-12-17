# Historical Model Deployment Manifest - xgb-0001

> Historical XGBoost deployment record. This is not the active runtime model. The verified active deployment is Random Forest `random-forest-v1.0.0`; see `API_CONTRACT.md` and `DEMO_RUNBOOK.md`.
## 1. Deployment identity

| Field | Value |
|---|---|
| Model version | `xgb-0001` |
| Algorithm | XGBoost (`xgboost-cpu==3.2.0`) |
| Deployment status | Development deployment |
| Artifact | `models/xgb-0001.joblib` |
| Feature schema | `1.0.0` |
| Feature count | 12 |
| Artifact SHA-256 | `C222C4D723FA760EA10FB1511716DCF5F929A59FC70E18216629F2C6533AD65A` |

The artifact is local and is not committed to Git. The digest above was
calculated for the local artifact on 16 December 2026. Recalculate the
digest after replacing or rebuilding the artifact, and verify a privately
shared copy against the expected digest before using it.

## 2. Runtime decision thresholds

| Setting | Value |
|---|---:|
| REVIEW threshold | `0.6987002789974213` |
| HIGH_RISK threshold | `0.7088562846183777` |

The thresholds are stored in the model artifact and returned by the inference
service. They are development thresholds selected from synthetic PaySim
validation data; they are not approved production thresholds.

## 3. Feature schema

The artifact expects exactly these 12 features, in the order stored in the
artifact:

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

The definitions and state-handling rules are maintained in
[`FEATURE_SPEC.md`](./FEATURE_SPEC.md).

## 4. Training configuration

Recorded XGBoost hyperparameters:

| Parameter | Value |
|---|---:|
| `n_estimators` | 7 |
| `learning_rate` | 0.1 |
| `subsample` | 0.8 |
| `colsample_bytree` | 0.8 |
| `tree_method` | `hist` |
| `eval_metric` | `aucpr` |
| `max_depth` | 4 |
| `min_child_weight` | 1 |
| `scale_pos_weight` | 532.5766584090284 |
| `n_jobs` | 8 |

The recorded environment was Python 3.11.5, NumPy 2.4.6, pandas 3.0.5,
scikit-learn 1.9.1, XGBoost 3.2.0, joblib 1.6.0, and pyarrow 25.0.1.
Complete training and evaluation records are in
[`baseline_metrics.json`](./results/baseline_metrics.json).

## 5. Evaluation summary

The results below are on synthetic PaySim data. “Review” and “High risk”
counts apply at the two runtime thresholds above.

| Split | PR-AUC |
|---|---:|
| Validation | 1.0 |
| Test | 0.9999999999999999 |

Confusion counts at the runtime thresholds:

| Split | Tier | TP | FP | FN | TN |
|---|---|---:|---:|---:|---:|
| Validation | Review | 561 | 0 | 9 | 423,278 |
| Validation | High risk | 530 | 0 | 40 | 423,278 |
| Test | Review | 1,226 | 0 | 20 | 273,037 |
| Test | High risk | 1,154 | 0 | 92 | 273,037 |

The test split contains 274,283 scored rows and 1,246 fraud cases. These
synthetic-dataset metrics do not establish accuracy on real transactions or
generalization to Nepal's financial system. See
[`model_evaluation_and_limitations_v1.0.0.md`](./results/model_evaluation_and_limitations_v1.0.0.md)
for the evaluation limitations and model comparison.

## 6. Deployment notes

- The inference service loads `models/xgb-0001.joblib` from a read-only model
  mount; the artifact is not baked into the Docker image.
- The core-api model registry must contain matching `xgb-0001` metadata,
  feature schema, and thresholds.
- A model-version or threshold change requires a matching registry update and
  a new deployment record. Do not silently overwrite an existing registration.
