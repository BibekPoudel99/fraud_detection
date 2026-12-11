# Baseline models and metrics table (S1-11)

Run: 2026-12-11T11:34:56+00:00 UTC | profile `full` | feature schema `1.0.0` | seed 42 | config sha256 `ad6cc876c7e3404a` | git `96ed3a307d`

Libraries: python 3.11.5, numpy 2.4.6, pandas 3.0.5, scikit-learn 1.9.1, xgboost 3.2.0, joblib 1.6.0, pyarrow 25.0.1. Platform: Windows-10-10.0.26300-SP0.

Final split: **test**. Denominator: scored rows (`TRANSFER` + `CASH_OUT`). Reproducibility check: identical to the previous run at 1e-6 (timings excluded).

## Observations (mechanical)

- Final split: test; 274,283 scored rows, 1,246 fraud, base rate 0.00454 (0.00197 over all 633,874 rows).
- Highest PR-AUC among the all12 models: XGBoost (1.0000); Logistic Regression 0.9951; a no-skill model scores about the base rate, 0.0045.
- Best rule by F1: R3 drained & amount>200,000 (F1 0.0287, recall 0.6589, precision 0.0147).
- R1 fired on 3 scored rows of the final split (recall 0.0024); it is reported as supplied.
- High_risk fell back to the F1-optimal threshold (precision floor 0.9 not reached on validation) for: XGBoost [no_stateful].

## Splits and denominators

| split | rows_all_types | scored_rows | fraud | fraud_rate_scored | fraud_rate_all_rows | step_min | step_max |
|---|---|---|---|---|---|---|---|
| train | 4,433,703 | 1,938,484 | 3,633 | 0.00187 | 0.00082 | 1 | 322 |
| validation | 973,173 | 423,848 | 570 | 0.00134 | 0.00059 | 323 | 377 |
| test | 633,874 | 274,283 | 1,246 | 0.00454 | 0.00197 | 378 | 489 |
| replay | 321,870 | 133,794 | 2,764 | 0.02066 | 0.00859 | 490 | 743 |

## Headline: rules R1-R3 and models (flag at REVIEW)

Final split `test`, base rate 0.00454. Rules are yes/no (PR-AUC n/a). Models are flagged when `p >= review` (REVIEW or HIGH_RISK tier); thresholds were chosen on validation.

| row | split | scored_rows | fraud | base_rate | pr_auc | tp | fp | fn | tn | precision | recall | f1 | flagged_per_1000 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| R1 isFlaggedFraud=1 | test | 274,283 | 1,246 | 0.00454 | n/a | 3 | 0 | 1,243 | 273,037 | 1.0000 | 0.0024 | 0.0048 | 0.0109 |
| R2 drained (orig_drained) | test | 274,283 | 1,246 | 0.00454 | n/a | 1,207 | 115,728 | 39 | 157,309 | 0.0103 | 0.9687 | 0.0204 | 426.3297 |
| R3 drained & amount>200,000 | test | 274,283 | 1,246 | 0.00454 | n/a | 821 | 55,047 | 425 | 217,990 | 0.0147 | 0.6589 | 0.0287 | 203.6874 |
| Logistic Regression [all12] flag at REVIEW | test | 274,283 | 1,246 | 0.00454 | 0.9951 | 1,147 | 2 | 99 | 273,035 | 0.9983 | 0.9205 | 0.9578 | 4.1891 |
| Logistic Regression [no_balance] flag at REVIEW | test | 274,283 | 1,246 | 0.00454 | 0.7690 | 1,167 | 3,482 | 79 | 269,555 | 0.2510 | 0.9366 | 0.3959 | 16.9496 |
| Random Forest [all12] flag at REVIEW | test | 274,283 | 1,246 | 0.00454 | 0.9999 | 1,179 | 0 | 67 | 273,037 | 1.0000 | 0.9462 | 0.9724 | 4.2985 |
| Random Forest [no_balance] flag at REVIEW | test | 274,283 | 1,246 | 0.00454 | 0.9997 | 1,180 | 0 | 66 | 273,037 | 1.0000 | 0.9470 | 0.9728 | 4.3021 |
| XGBoost [all12] flag at REVIEW | test | 274,283 | 1,246 | 0.00454 | 1.0000 | 1,226 | 0 | 20 | 273,037 | 1.0000 | 0.9839 | 0.9919 | 4.4698 |
| XGBoost [no_balance] flag at REVIEW | test | 274,283 | 1,246 | 0.00454 | 0.9937 | 1,188 | 35 | 58 | 273,002 | 0.9714 | 0.9535 | 0.9623 | 4.4589 |

## Models flagged at HIGH_RISK only

| row | split | base_rate | threshold | rule_used | tp | fp | fn | tn | precision | recall | f1 | flagged_per_1000 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Logistic Regression [all12] flag at HIGH_RISK | test | 0.00454 | 0.98937 | precision_floor | 1,145 | 2 | 101 | 273,035 | 0.9983 | 0.9189 | 0.9570 | 4.1818 |
| Logistic Regression [no_balance] flag at HIGH_RISK | test | 0.00454 | 0.99583 | precision_floor | 356 | 17 | 890 | 273,020 | 0.9544 | 0.2857 | 0.4398 | 1.3599 |
| Random Forest [all12] flag at HIGH_RISK | test | 0.00454 | 0.99163 | precision_floor | 1,174 | 0 | 72 | 273,037 | 1.0000 | 0.9422 | 0.9702 | 4.2803 |
| Random Forest [no_balance] flag at HIGH_RISK | test | 0.00454 | 0.96837 | precision_floor | 1,177 | 0 | 69 | 273,037 | 1.0000 | 0.9446 | 0.9715 | 4.2912 |
| XGBoost [all12] flag at HIGH_RISK | test | 0.00454 | 0.70886 | precision_floor | 1,154 | 0 | 92 | 273,037 | 1.0000 | 0.9262 | 0.9617 | 4.2073 |
| XGBoost [no_balance] flag at HIGH_RISK | test | 0.00454 | 0.99367 | precision_floor | 1,188 | 35 | 58 | 273,002 | 0.9714 | 0.9535 | 0.9623 | 4.4589 |

## Ablation (2 x 2 feature groups)

`all12` = production schema; `no_balance` removes the 4 balance-consistency features; `no_stateful` removes the 2 recipient-history features; `stateless6` removes both. Each cell has its own validation-chosen setting.

| model | fset | n_features | pr_auc | f1@review | recall@review | precision@review | val_pr_auc |
|---|---|---|---|---|---|---|---|
| Logistic Regression | all12 | 12 | 0.9951 | 0.9578 | 0.9205 | 0.9983 | 0.9997 |
| Logistic Regression | no_balance | 8 | 0.7690 | 0.3959 | 0.9366 | 0.2510 | 0.6306 |
| Logistic Regression | no_stateful | 10 | 0.9952 | 0.9570 | 0.9189 | 0.9983 | 0.9997 |
| Logistic Regression | stateless6 | 6 | 0.7405 | 0.4326 | 0.9382 | 0.2811 | 0.5894 |
| Random Forest | all12 | 12 | 0.9999 | 0.9724 | 0.9462 | 1.0000 | 1.0000 |
| Random Forest | no_balance | 8 | 0.9997 | 0.9728 | 0.9470 | 1.0000 | 1.0000 |
| Random Forest | no_stateful | 10 | 1.0000 | 0.9625 | 0.9278 | 1.0000 | 1.0000 |
| Random Forest | stateless6 | 6 | 1.0000 | 0.9630 | 0.9286 | 1.0000 | 1.0000 |
| XGBoost | all12 | 12 | 1.0000 | 0.9919 | 0.9839 | 1.0000 | 1.0000 |
| XGBoost | no_balance | 8 | 0.9937 | 0.9623 | 0.9535 | 0.9714 | 0.9844 |
| XGBoost | no_stateful | 10 | 1.0000 | 0.9841 | 0.9687 | 1.0000 | 1.0000 |
| XGBoost | stateless6 | 6 | 0.9904 | 0.9667 | 0.9775 | 0.9560 | 0.9750 |

### Bootstrap intervals (approximate, 200 resamples, percentile [2.5, 97.5])

| model | fset | pr_auc | ci_low | ci_high |
|---|---|---|---|---|
| Logistic Regression | all12 | 0.9951 | 0.9909 | 0.9984 |
| Logistic Regression | no_balance | 0.7690 | 0.7479 | 0.7880 |
| Logistic Regression | no_stateful | 0.9952 | 0.9910 | 0.9985 |
| Logistic Regression | stateless6 | 0.7405 | 0.7187 | 0.7614 |
| Random Forest | all12 | 0.9999 | 0.9999 | 1.0000 |
| Random Forest | no_balance | 0.9997 | 0.9993 | 1.0000 |
| Random Forest | no_stateful | 1.0000 | 0.9999 | 1.0000 |
| Random Forest | stateless6 | 1.0000 | 0.9999 | 1.0000 |
| XGBoost | all12 | 1.0000 | 1.0000 | 1.0000 |
| XGBoost | no_balance | 0.9937 | 0.9906 | 0.9958 |
| XGBoost | no_stateful | 1.0000 | 1.0000 | 1.0000 |
| XGBoost | stateless6 | 0.9904 | 0.9867 | 0.9937 |

| comparison | delta_pr_auc | ci_low | ci_high | interval_excludes_0 |
|---|---|---|---|---|
| Logistic Regression: all12 minus no_balance | 0.2262 | 0.2072 | 0.2478 | yes |
| Logistic Regression: all12 minus no_stateful | -0.0001 | -0.0003 | -0.0000 | yes |
| Logistic Regression: all12 minus stateless6 | 0.2546 | 0.2346 | 0.2771 | yes |
| Random Forest: all12 minus no_balance | 0.0002 | -0.0000 | 0.0006 | no |
| Random Forest: all12 minus no_stateful | -0.0000 | -0.0000 | 0.0000 | no |
| Random Forest: all12 minus stateless6 | -0.0000 | -0.0001 | 0.0000 | no |
| XGBoost: all12 minus no_balance | 0.0063 | 0.0042 | 0.0094 | yes |
| XGBoost: all12 minus no_stateful | -0.0000 | -0.0000 | 0.0000 | no |
| XGBoost: all12 minus stateless6 | 0.0096 | 0.0063 | 0.0133 | yes |
| Random Forest minus Logistic Regression [all12] | 0.0048 | 0.0015 | 0.0090 | yes |
| XGBoost minus Logistic Regression [all12] | 0.0049 | 0.0016 | 0.0091 | yes |
| XGBoost minus Random Forest [all12] | 0.0001 | 0.0000 | 0.0001 | no |

## Risk tiers (all12 models)

| model | tier | rows | share_of_rows | fraud | share_of_all_fraud | fraud_rate_in_tier |
|---|---|---|---|---|---|---|
| Logistic Regression | APPROVE | 273,134 | 0.9958 | 99 | 0.0795 | 0.0004 |
| Logistic Regression | REVIEW | 2 | 0.0000 | 2 | 0.0016 | 1.0000 |
| Logistic Regression | HIGH_RISK | 1,147 | 0.0042 | 1,145 | 0.9189 | 0.9983 |
| Random Forest | APPROVE | 273,104 | 0.9957 | 67 | 0.0538 | 0.0002 |
| Random Forest | REVIEW | 5 | 0.0000 | 5 | 0.0040 | 1.0000 |
| Random Forest | HIGH_RISK | 1,174 | 0.0043 | 1,174 | 0.9422 | 1.0000 |
| XGBoost | APPROVE | 273,057 | 0.9955 | 20 | 0.0161 | 0.0001 |
| XGBoost | REVIEW | 72 | 0.0003 | 72 | 0.0578 | 1.0000 |
| XGBoost | HIGH_RISK | 1,154 | 0.0042 | 1,154 | 0.9262 | 1.0000 |

## Validation vs final split at the same thresholds

| model | val_base_rate | final_base_rate | val_recall@review | final_recall@review | val_precision@review | final_precision@review | val_flagged_per_1000 | final_flagged_per_1000 |
|---|---|---|---|---|---|---|---|---|
| Logistic Regression | 0.00134 | 0.00454 | 0.9509 | 0.9205 | 0.9982 | 0.9983 | 1.2811 | 4.1891 |
| Random Forest | 0.00134 | 0.00454 | 0.9544 | 0.9462 | 1.0000 | 1.0000 | 1.2835 | 4.2985 |
| XGBoost | 0.00134 | 0.00454 | 0.9842 | 0.9839 | 1.0000 | 1.0000 | 1.3236 | 4.4698 |

## Tuning (validation PR-AUC of every tried setting)

| model | fset | params | val_ap | fit_seconds | n_iter | converged | best_iteration |
|---|---|---|---|---|---|---|---|
| lr | all12 | {'C': 0.01} | 0.9997 | 4.0000 | 32.0000 | yes | n/a |
| lr | all12 | {'C': 0.1} | 0.9995 | 3.9000 | 33.0000 | yes | n/a |
| lr | all12 | {'C': 1.0} | 0.9995 | 3.9000 | 32.0000 | yes | n/a |
| lr | all12 | {'C': 10.0} | 0.9995 | 3.6000 | 32.0000 | yes | n/a |
| lr | no_balance | {'C': 0.01} | 0.5930 | 2.7000 | 27.0000 | yes | n/a |
| lr | no_balance | {'C': 0.1} | 0.6245 | 2.7000 | 30.0000 | yes | n/a |
| lr | no_balance | {'C': 1.0} | 0.6299 | 2.6000 | 31.0000 | yes | n/a |
| lr | no_balance | {'C': 10.0} | 0.6306 | 2.6000 | 31.0000 | yes | n/a |
| lr | no_stateful | {'C': 0.01} | 0.9997 | 3.6000 | 30.0000 | yes | n/a |
| lr | no_stateful | {'C': 0.1} | 0.9996 | 4.3000 | 35.0000 | yes | n/a |
| lr | no_stateful | {'C': 1.0} | 0.9995 | 4.3000 | 35.0000 | yes | n/a |
| lr | no_stateful | {'C': 10.0} | 0.9995 | 4.0000 | 35.0000 | yes | n/a |
| lr | stateless6 | {'C': 0.01} | 0.5487 | 3.2000 | 27.0000 | yes | n/a |
| lr | stateless6 | {'C': 0.1} | 0.5828 | 2.9000 | 29.0000 | yes | n/a |
| lr | stateless6 | {'C': 1.0} | 0.5888 | 2.8000 | 30.0000 | yes | n/a |
| lr | stateless6 | {'C': 10.0} | 0.5894 | 2.8000 | 30.0000 | yes | n/a |
| rf | all12 | {'max_depth': 10, 'min_samples_leaf': 50} | 1.0000 | 138.2000 | n/a | n/a | n/a |
| rf | all12 | {'max_depth': 16, 'min_samples_leaf': 20} | 1.0000 | 166.0000 | n/a | n/a | n/a |
| rf | all12 | {'max_depth': 24, 'min_samples_leaf': 5} | 1.0000 | 168.3000 | n/a | n/a | n/a |
| rf | no_balance | {'max_depth': 10, 'min_samples_leaf': 50} | 1.0000 | 171.7000 | n/a | n/a | n/a |
| rf | no_balance | {'max_depth': 16, 'min_samples_leaf': 20} | 1.0000 | 139.3000 | n/a | n/a | n/a |
| rf | no_balance | {'max_depth': 24, 'min_samples_leaf': 5} | 0.9993 | 145.1000 | n/a | n/a | n/a |
| rf | no_stateful | {'max_depth': 10, 'min_samples_leaf': 50} | 1.0000 | 171.5000 | n/a | n/a | n/a |
| rf | no_stateful | {'max_depth': 16, 'min_samples_leaf': 20} | 1.0000 | 160.0000 | n/a | n/a | n/a |
| rf | no_stateful | {'max_depth': 24, 'min_samples_leaf': 5} | 1.0000 | 167.7000 | n/a | n/a | n/a |
| rf | stateless6 | {'max_depth': 10, 'min_samples_leaf': 50} | 1.0000 | 164.6000 | n/a | n/a | n/a |
| rf | stateless6 | {'max_depth': 16, 'min_samples_leaf': 20} | 0.9999 | 152.0000 | n/a | n/a | n/a |
| rf | stateless6 | {'max_depth': 24, 'min_samples_leaf': 5} | 0.9984 | 141.5000 | n/a | n/a | n/a |
| xgb | all12 | {'max_depth': 4, 'min_child_weight': 1} | 1.0000 | 5.6000 | n/a | n/a | 6.0000 |
| xgb | all12 | {'max_depth': 4, 'min_child_weight': 10} | 1.0000 | 5.7000 | n/a | n/a | 6.0000 |
| xgb | all12 | {'max_depth': 6, 'min_child_weight': 1} | 1.0000 | 6.1000 | n/a | n/a | 4.0000 |
| xgb | all12 | {'max_depth': 6, 'min_child_weight': 10} | 1.0000 | 6.1000 | n/a | n/a | 4.0000 |
| xgb | no_balance | {'max_depth': 4, 'min_child_weight': 1} | 0.9769 | 7.2000 | n/a | n/a | 14.0000 |
| xgb | no_balance | {'max_depth': 4, 'min_child_weight': 10} | 0.9769 | 7.2000 | n/a | n/a | 14.0000 |
| xgb | no_balance | {'max_depth': 6, 'min_child_weight': 1} | 0.9840 | 14.5000 | n/a | n/a | 40.0000 |
| xgb | no_balance | {'max_depth': 6, 'min_child_weight': 10} | 0.9844 | 16.1000 | n/a | n/a | 48.0000 |
| xgb | no_stateful | {'max_depth': 4, 'min_child_weight': 1} | 1.0000 | 5.4000 | n/a | n/a | 0.0000 |
| xgb | no_stateful | {'max_depth': 4, 'min_child_weight': 10} | 1.0000 | 5.3000 | n/a | n/a | 0.0000 |
| xgb | no_stateful | {'max_depth': 6, 'min_child_weight': 1} | 1.0000 | 6.1000 | n/a | n/a | 0.0000 |
| xgb | no_stateful | {'max_depth': 6, 'min_child_weight': 10} | 1.0000 | 6.1000 | n/a | n/a | 0.0000 |
| xgb | stateless6 | {'max_depth': 4, 'min_child_weight': 1} | 0.9654 | 7.5000 | n/a | n/a | 14.0000 |
| xgb | stateless6 | {'max_depth': 4, 'min_child_weight': 10} | 0.9654 | 7.5000 | n/a | n/a | 14.0000 |
| xgb | stateless6 | {'max_depth': 6, 'min_child_weight': 1} | 0.9750 | 8.6000 | n/a | n/a | 14.0000 |
| xgb | stateless6 | {'max_depth': 6, 'min_child_weight': 10} | 0.9745 | 8.5000 | n/a | n/a | 14.0000 |

## Stateful-feature distribution (train split)

| dest_inbound_transfer_count_24h | rows | share_of_rows | fraud | fraud_rate |
|---|---|---|---|---|
| 0 | 1,542,008 | 0.79547 | 3,419 | 0.00222 |
| 1 | 285,392 | 0.14722 | 152 | 0.00053 |
| 2 | 66,134 | 0.03412 | 38 | 0.00057 |
| 3-4 | 33,089 | 0.01707 | 17 | 0.00051 |
| 5-9 | 10,525 | 0.00543 | 7 | 0.00067 |
| 10+ | 1,336 | 0.00069 | 0 | 0.00000 |

| dest_has_prior_inbound_transfer | rows | share_of_rows | fraud | fraud_rate |
|---|---|---|---|---|
| 0 | 1,048,045 | 0.54065 | 3,070 | 0.00293 |
| 1 | 890,439 | 0.45935 | 563 | 0.00063 |

## Artifacts

| model | model_version | path | size_mb | review | high_risk | high_risk_rule |
|---|---|---|---|---|---|---|
| Logistic Regression | lr-0001 | models\lr-0001.joblib | 0.00000 | 0.98927 | 0.98937 | precision_floor |
| Random Forest | rf-0001 | models\rf-0001.joblib | 0.80000 | 0.99133 | 0.99163 | precision_floor |
| XGBoost | xgb-0001 | models\xgb-0001.joblib | 0.00000 | 0.69870 | 0.70886 | precision_floor |

## Interpretation

## Interpretation

Written on 9 Dec 2026, after the tables above were read. **Denominator:** scored rows (`TRANSFER` + `CASH_OUT`). **Base rates:** test 0.00454 (the split every model number below is computed on), validation 0.00134, train 0.00187, replay pool 0.02066 (not evaluated here). Intervals are the approximate bootstrap intervals above (200 resamples of the rows of one split, PR-AUC only). Recall and precision at a threshold have no interval, so differences in them are descriptive.

### 1. Rules versus models

- The best rule by F1 is R3 (drained and amount above 200,000): F1 0.0287, recall 0.6589, precision 0.0147. R2 (drained) catches 1,207 of 1,246 frauds (recall 0.9687) but flags 426 of every 1,000 scored rows, so its precision is 0.0103. R1 (the simulator's own flag) fired on 3 rows (recall 0.0024).
- At their REVIEW thresholds the three `all12` models reach F1 0.9578 (Logistic Regression), 0.9724 (Random Forest) and 0.9919 (XGBoost), flagging 4.2 to 4.5 rows per 1,000 against a fraud rate of 4.5 per 1,000.
- No one-line rule came close to a model, so the FEATURE_SPEC 6.1 flag was not raised.

### 2. Model comparison on the full feature set

| model | PR-AUC (test) | 95% interval |
|---|---|---|
| Logistic Regression | 0.9951 | 0.9909 to 0.9984 |
| Random Forest | 0.9999 | 0.9999 to 1.0000 |
| XGBoost | 1.0000 | 1.0000 to 1.0000 |

Random Forest minus Logistic Regression is +0.0048 (0.0015 to 0.0090) and XGBoost minus Logistic Regression is +0.0049 (0.0016 to 0.0091); both intervals exclude 0. XGBoost minus Random Forest is +0.0001 and its interval does not exclude 0, so those two cannot be separated. All three sit close to the PR-AUC ceiling, which leaves little room to separate models. XGBoost caught the most frauds at its REVIEW threshold (recall 0.9839, against 0.9462 and 0.9205), with no false positives for XGBoost and Random Forest and 2 for Logistic Regression.

### 3. Ranking is better than the thresholds suggest

Recall at the validation-chosen REVIEW threshold fell between validation and test for Logistic Regression (0.9509 to 0.9205) and Random Forest (0.9544 to 0.9462), and held for XGBoost (0.9842 to 0.9839). For XGBoost the PR-AUC is 1.0000 while 20 frauds still sit below the REVIEW threshold. That suggests, but does not prove, that these 20 are ranked above nearly all legitimate rows and are missed because of where the threshold sits, not because of the ranking. Scores are not calibrated probabilities (API_CONTRACT section 6), so a threshold fixed on validation can move on another period.

### 4. The three tiers are nearly two on this data

For Logistic Regression and Random Forest the REVIEW and HIGH_RISK thresholds almost coincide (0.98927 and 0.98937; 0.99133 and 0.99163), and the REVIEW tier holds only 2 and 5 test rows. Only XGBoost has a populated middle tier: 72 REVIEW rows, all fraud, which adds 5.8 points of recall at no cost in false positives. Scores on this data are close to two-valued, so do not describe the tiers as a graded risk scale without this caveat.

### 5. Ablation

| change | Logistic Regression | Random Forest | XGBoost |
|---|---|---|---|
| remove balance-consistency group (all12 minus no_balance, PR-AUC) | +0.2262 (0.2072 to 0.2478) | +0.0002 (-0.0000 to 0.0006) | +0.0063 (0.0042 to 0.0094) |
| remove stateful pair (all12 minus no_stateful, PR-AUC) | -0.0001 (-0.0003 to -0.0000) | -0.0000 (-0.0000 to 0.0000) | -0.0000 (-0.0000 to 0.0000) |

- **Balance-consistency group.** Logistic Regression depends on it heavily (PR-AUC 0.9951 falls to 0.7690, and to 0.7405 with the stateful pair removed too). Random Forest does not need it (0.9997) and XGBoost loses little (0.9937; 0.9904 with neither group). A reasonable reading is that these four features hand a linear model relationships that trees can build for themselves from the other columns. Which of the remaining features carry the signal was not measured here. This is the simulator-artefact risk named in FEATURE_SPEC section 3: the strong results rest on how PaySim writes balances, and say nothing about whether the same structure exists in real payment data.
- **Stateful pair.** Removing the two recipient-history features changes no model's PR-AUC by a margin that matters. For Logistic Regression the interval excludes 0 but at the fourth decimal, and the direction is that the model without them is marginally better. This is "no evidence of benefit", not "evidence of no benefit": every cell is at or near the PR-AUC ceiling, so this test could not show a gain even if one existed on harder data.
- **What the two features look like on their own (train split, 1,938,484 scored rows, 3,633 fraud).** 94.1% of train frauds (3,419) have `dest_inbound_transfer_count_24h` = 0, against 79.5% of all scored rows; the fraud rate is 0.00222 at count 0 and 0.00051 to 0.00067 for counts 1 to 9. None of the 1,336 rows with a count of 10 or more is fraud. For `dest_has_prior_inbound_transfer`, the fraud rate is 0.00293 when the recipient has no earlier inbound transfer and 0.00063 when it has (4.6 times higher). Each is informative alone and behaves as "the recipient is new", not as the fan-in (mule recipient) idea described for feature 11 in FEATURE_SPEC section 3. The pair is redundant once the other features are present.

### 6. A one-tree model separates this data

XGBoost on the 10 features without the stateful pair stopped at its first tree (`best_iteration` 0, refit with 1 tree), has only 10 distinct validation scores and still reaches validation and test PR-AUC of 1.0000 (test recall 0.9687 at its REVIEW threshold, precision 1.0000). On validation, 565 of the 570 frauds share its top score with no legitimate row. PaySim's labelled fraud in these two types is therefore close to rule-like given the balance features, and R1 to R3 are far weaker than a single tree because each uses at most two simple conditions (drained, amount above 200,000). The validation PR-AUC of several settings is at or near 1.0000, so choosing between them (and the tree counts of 1 to 7 for XGBoost) is not informative. Its HIGH_RISK threshold used the rule added as D-13 in SPRINT1_ISSUES.md; the notebook's Observations line words that case as the F1 fallback, which is generic text and not the reason here.

### 7. What this does not show

- The data are synthetic. Near-perfect separation is a property of PaySim and its simulator (the explanation is my reading and is unconfirmed), not evidence about fraud in Nepali mobile-banking or wallet traffic (claim wording locked on 2 Nov 2026).
- The replay pool (base rate 0.02066, about 4.6 times the test base rate) was not loaded, so precision, flagged volume and recall there are unmeasured.
- One seed (42), one chronological split, one test read. The bootstrap resamples rows and ignores that rows from the same accounts or steps are related, so the intervals are probably narrower than the true uncertainty (by how much is unconfirmed).
- Precision and PR-AUC depend on the base rate of the split, so the validation figures in this file are not comparable to the test figures.
