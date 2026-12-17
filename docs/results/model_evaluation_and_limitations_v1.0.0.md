# Random Forest Model Evaluation and Limitations

**Project:** Real-Time Financial Transaction Monitoring and Fraud Risk Assessment
**Feature schema:** 1.0.0
**Dataset:** PaySim
**Evaluation status:** Diagnostic evaluation; not production validation

**Status note (16 Dec 2026):** This is the earlier Random Forest diagnostic report, not the current deployed model report. The deployed `xgb-0001` replay-pool evaluation is recorded in `docs/results/replay_evaluation_xgb-0001.md`; the baseline/test-split comparison remains in `docs/results/baseline_metrics.md`. Statements below that further frozen evaluation is required describe the state when this historical report was written.

## 1. Objective

This report documents the Random Forest baseline and two feature-ablation
experiments. It compares validation and chronological test results, records
false-negative investigations, and identifies limitations that affect the
interpretation of model performance.

The experiments are intended to assess the technical feasibility of the
PaySim fraud-detection pipeline. They do not establish production readiness
or real-world fraud-detection accuracy in Nepal.

## 2. Dataset and split methodology

The source PaySim dataset contains:

- 6,362,620 transaction records.
- 8,213 fraud-labelled records.
- Approximately 0.13% fraud prevalence in the complete dataset.

Only TRANSFER and CASH_OUT records are included in the model feature dataset.
The feature engineering pipeline uses the shared feature implementation
and processes records chronologically.

The split is chronological, based on original PaySim row positions, with
boundaries aligned to PaySim step starts:

| Partition | Original PaySim steps | Scored rows | Fraud rows |
|---|---:|---:|---:|
| Training | 1–322 | 1,938,484 | 3,633 |
| Validation | 323–377 | 423,848 | 570 |
| Test | 378–489 | 274,283 | 1,246 |
| Replay | 490–743 | 133,794 | 2,764 |
| **Total** | | **2,770,409** | **8,213** |

Dataset fingerprint (SHA-256):

`71053154abaec1795660cdb264707c0922f5e0837b6ab5af66bcb148e0573077`

The replay partition was not used to train the reported models. It remains
a candidate for a later frozen-model chronological evaluation.

## 3. Model configurations

All three experiments use RandomForestClassifier with:

- 50 estimators.
- Maximum tree depth of 16.
- Maximum training sample fraction per tree of 0.1.
- Minimum samples per leaf of 2.
- Square-root feature selection.
- `class_weight="balanced_subsample"`.
- Random state 42.
- Two parallel jobs.

### 3.1 Full model

Uses all 12 features from feature schema 1.0.0.

### 3.2 Balance ablation

Uses 8 features and excludes:

- `orig_balance_error`
- `dest_balance_error`
- `dest_old_balance_zero`
- `dest_new_balance_zero`

This experiment examines whether balance-consistency features are necessary
for the observed performance.

### 3.3 Stateful ablation

Uses 10 features and excludes:

- `dest_inbound_transfer_count_24h`
- `dest_has_prior_inbound_transfer`

This experiment examines the contribution of recipient-history features.

## 4. Validation results

All experiments used the same training and validation partitions.

| Metric | Full 12-feature | Balance ablation 8-feature | Stateful ablation 10-feature |
|---|---:|---:|---:|
| Average precision | 1.000000 | 1.000000 | 1.000000 |
| Precision | 1.000000 | 1.000000 | 1.000000 |
| Recall | 1.000000 | 1.000000 | 1.000000 |
| F1 | 1.000000 | 1.000000 | 1.000000 |
| False positives | 0 | 0 | 0 |
| False negatives | 0 | 0 | 0 |

Validation-selected thresholds:

| Experiment | Threshold |
|---|---:|
| Full model | 0.7199605877 |
| Balance ablation | 0.7200000000 |
| Stateful ablation | 0.7577509554 |

All three models classified all 423,848 validation records correctly,
including all 570 labelled fraud records.

The identical perfect validation metrics across substantially different
feature sets are noteworthy. They warrant caution and further investigation
rather than an assumption that the models will generalize equally well.

## 5. Chronological test results

The test partition contains 274,283 scored records, including 1,246 fraud
records. It was not used for model fitting or threshold selection.

| Metric | Full 12-feature | Balance ablation 8-feature | Stateful ablation 10-feature |
|---|---:|---:|---:|
| Average precision | 0.9999923 | 0.9999627 | 0.9999923 |
| Precision | 1.0000000 | 1.0000000 | 1.0000000 |
| Recall | 0.9951846 | 0.9967897 | 0.9951846 |
| F1 | 0.9975865 | 0.9983923 | 0.9975865 |
| True negatives | 273,037 | 273,037 | 273,037 |
| False positives | 0 | 0 | 0 |
| False negatives | 6 | 4 | 6 |
| True positives | 1,240 | 1,242 | 1,240 |

Thresholds used were the thresholds selected from validation:

- Full model: 0.7199605877
- Balance ablation: 0.72
- Stateful ablation: 0.7577509554

The eight-feature model detected two additional fraud records on this
test partition. Removing stateful features did not change the full model's
reported test confusion matrix.

These results are specific to this PaySim partition and should not be
interpreted as expected performance on real financial transactions.

## 6. False-negative investigation

### 6.1 Full model

The full model produced six false negatives:

- Three TRANSFER records.
- Three CASH_OUT records.

The investigated TRANSFER records exhibited unchanged destination balances.
The three missed CASH_OUT records included unusual zero-amount transactions.

### 6.2 Balance-ablation model

The eight-feature model produced four false negatives, all CASH_OUT:

| Original PaySim row (zero-based) | Step | Amount | Origin balance before | Origin balance after | Probability |
|---:|---:|---:|---:|---:|---:|
| 5,509,072 | 380 | 49,076.27 | 49,076.27 | 0.00 | 0.698010 |
| 5,563,714 | 387 | 0.00 | 0.00 | 0.00 | 0.119852 |
| 5,996,408 | 425 | 0.00 | 0.00 | 0.00 | 0.259594 |
| 5,996,410 | 425 | 0.00 | 0.00 | 0.00 | 0.119852 |

All four records have `isFraud = 1` and `isFlaggedFraud = 0`.

The first record is a positive-amount CASH_OUT transaction that drains the
origin balance. Its predicted probability is close to, but below, the
validation-selected threshold of 0.72.

The other three records have zero transaction amounts and zero origin
balances, with unchanged destination balances. These are unusual records
in the simulator and may reflect limitations of the dataset's fraud
generation process.

These observations are descriptive. They do not establish that the
records are representative of real-world fraud patterns.

## 7. Feature-ablation interpretation

The balance ablation did not reduce the observed test performance. It
detected two additional fraud records compared with the full model.

The stateful ablation produced the same test confusion matrix as the full
model.

This suggests that the four balance-consistency features and two
recipient-history features did not provide a measurable improvement in
these particular test results.

However, the test results are exceptionally strong even after removing
features. This means the apparent predictive signal may be strongly tied
to characteristics of PaySim's simulated transaction and fraud-generation
process.

Feature ablation alone cannot establish the absence of dataset-specific
patterns or prove generalization to real financial institutions.

## 8. Important limitations

1. **Synthetic dataset:** PaySim is a simulator-derived dataset and is not
   a representative sample of Nepal's actual digital-payment ecosystem.

2. **Dataset-specific patterns:** The near-perfect validation and test
   scores may reflect highly distinctive patterns in the simulator's
   fraud-generation process.

3. **Limited external validity:** Results on PaySim do not establish
   detection accuracy for real bank transfers, wallets, QR payments, or
   other Nepalese payment systems.

4. **No real-world ground truth:** The project does not have independently
   labelled Nepalese transaction data with which to measure real-world
   fraud-detection performance.

5. **Threshold dependence:** Risk-tier decisions depend on configured
   thresholds. The training-selected model threshold and the deployed
   review/high-risk tier boundaries are separate configuration decisions
   and must be reconciled and documented.

6. **Test partition diagnostics:** The chronological test partition has
   been examined repeatedly for false negatives and feature ablations.
   It must therefore be described as a diagnostic test partition, not as
   an untouched final holdout for future model selection.

7. **Replay partition:** The later chronological replay partition has
   not been used in the reported training, validation, or test metrics.
   It is a candidate for a final frozen-model evaluation, provided that
   model features, artifact, and evaluation procedure are fixed before
   examining its results.

8. **Operational scope:** Successful offline evaluation does not establish
   production throughput, sub-millisecond latency, a service-level
   agreement, or production fraud-prevention effectiveness.

## 9. Current model-selection position

The full 12-feature model remains the existing baseline.

The eight-feature balance-ablation model is a promising simpler candidate
because it achieved comparable validation results and slightly better
results on the examined test partition.

No model replacement or retraining is authorized by this report alone.

Before selecting a final candidate:

1. Freeze the candidate model and its feature list.
2. Verify that the inference service uses exactly the same feature order
   and schema.
3. Reconcile model probability thresholds with the deployed risk-tier
   thresholds.
4. Evaluate the frozen candidate on the later chronological replay
   partition.
5. Record the replay results without using them to tune the candidate.
6. Document the limitations of synthetic-data evaluation.

## 10. Conclusion

The experiments demonstrate that the project has a functioning
PaySim-based feature-engineering and model-inference workflow.

All three Random Forest variants achieved perfect validation metrics and
exceptionally high chronological test metrics. The balance-ablation
experiment achieved slightly higher recall on the examined test partition
while using four fewer features.

These results are encouraging for the technical prototype, but they are
not evidence of production-ready fraud detection or proven effectiveness
against real Nepalese financial fraud.

Further frozen-model chronological evaluation and careful documentation
are required before making a final model-selection decision.

## 11. Frozen chronological replay evaluation

After the diagnostic test comparisons, the eight-feature balance-ablation
model was selected as the frozen replay-evaluation candidate.

The following settings were fixed before replay evaluation:

- Artifact: `random_forest_ablation_v1.0.0.joblib`
- Feature schema: 1.0.0
- Feature count: 8
- Threshold: 0.72, selected using validation
- Artifact SHA-256:
  `6b321ff9b6ec53ff5257bbd0170f9fccab1018a4034ac940fa91e39639c14a71`

The replay partition contains 133,794 scored records, including 2,764
fraud-labelled records.

### 11.1 Replay metrics

| Metric | Result |
|---|---:|
| Average precision | 0.9999889 |
| Precision | 1.0000000 |
| Recall | 0.9938495 |
| F1 | 0.9969153 |
| True negatives | 131,030 |
| False positives | 0 |
| False negatives | 17 |
| True positives | 2,747 |

Confusion matrix:

| | Predicted legitimate | Predicted fraud |
|---|---:|---:|
| Actual legitimate | 131,030 | 0 |
| Actual fraud | 17 | 2,747 |

The minimum predicted probability among fraud records was 0.119852.
The maximum predicted probability among legitimate records was 0.70.

### 11.2 Interpretation

At the validation-selected threshold of 0.72, the frozen candidate
identified 2,747 of 2,764 replay fraud records and missed 17.
No legitimate replay records were classified as fraud.

These results continue the exceptionally high performance observed in
the earlier PaySim partitions. They should be interpreted cautiously
because the dataset is synthetic and may contain simulator-specific
patterns that are not representative of real financial fraud.

The replay threshold was not adjusted after observing replay results.
The replay partition was not used for model fitting or threshold selection.

However, the candidate was selected after diagnostic comparisons on the
earlier test partition. Therefore, this replay result is an evaluation of
a frozen candidate, not a fully unbiased estimate from a model selected
without reference to earlier test results.

### 11.3 Evaluation artifact

The machine-readable results are saved in:

`docs/results/random_forest_replay_evaluation_v1.0.0.json`

The evaluated model artifact and its SHA-256 fingerprint are recorded
in that file.

## 12. Overall model-evaluation conclusion

The frozen eight-feature candidate achieved:

- Perfect precision on the examined validation, diagnostic test, and
  replay partitions.
- Recall of 99.38% on the chronological replay partition.
- 17 false negatives among 2,764 replay fraud records.
- No false positives among 131,030 replay legitimate records.

The results support the technical feasibility of the PaySim-based
prototype. They do not establish real-world fraud-detection effectiveness,
production readiness, or generalization to Nepalese digital-payment data.

The eight-feature candidate remains an evaluation candidate. The
deployed 12-feature model has not been replaced by this evaluation.

No threshold adjustment or retraining was performed using replay results.
