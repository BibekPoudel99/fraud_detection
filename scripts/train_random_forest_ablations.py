
"""Train Random Forest feature-group ablations sequentially."""

from __future__ import annotations

import gc
import json
from pathlib import Path

import joblib
import numpy as np

from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_recall_curve,
    precision_score,
    recall_score,
)


ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "cache"
MODELS = ROOT / "models"
RESULTS = ROOT / "docs" / "results"

X_PATH = CACHE / "training_X_v1.0.0.npy"
Y_PATH = CACHE / "training_y_v1.0.0.npy"
META_PATH = CACHE / "training_arrays_v1.0.0.json"

RANDOM_STATE = 42

EXPERIMENTS = [
    {
        "name": "Without balance-consistency group",
        "candidate": "balance_ablation",
        "excluded": [
            "orig_balance_error",
            "dest_balance_error",
            "dest_old_balance_zero",
            "dest_new_balance_zero",
        ],
        "model_file": "random_forest_ablation_v1.0.0.joblib",
        "result_file": "random_forest_ablation_v1.0.0.json",
    },
    {
        "name": "Without stateful group",
        "candidate": "stateful_ablation",
        "excluded": [
            "dest_inbound_transfer_count_24h",
            "dest_has_prior_inbound_transfer",
        ],
        "model_file": "random_forest_stateful_ablation_v1.0.0.joblib",
        "result_file": "random_forest_stateful_ablation_v1.0.0.json",
    },
]


def train_experiment(experiment, X, y, metadata):
    feature_names = metadata["feature_names"]

    excluded = experiment["excluded"]
    unknown = [name for name in excluded if name not in feature_names]

    if unknown:
        raise ValueError(f"Unknown excluded features: {unknown}")

    retained = [
        name for name in feature_names
        if name not in excluded
    ]

    indices = [
        feature_names.index(name)
        for name in retained
    ]

    train = metadata["split_ranges"]["train"]
    validation = metadata["split_ranges"]["validation"]

    train_start = train["start"]
    train_end = train["end_exclusive"]
    val_start = validation["start"]
    val_end = validation["end_exclusive"]

    print("\n" + "=" * 65)
    print(experiment["name"])
    print("=" * 65)
    print("Excluded:", excluded)
    print("Retained features:", len(retained))

    # Materialize only the required columns and splits.
    X_train = np.asarray(
        X[train_start:train_end, indices],
        dtype=np.float32,
    )
    y_train = np.asarray(
        y[train_start:train_end],
        dtype=np.uint8,
    )

    X_val = np.asarray(
        X[val_start:val_end, indices],
        dtype=np.float32,
    )
    y_val = np.asarray(
        y[val_start:val_end],
        dtype=np.uint8,
    )

    model = RandomForestClassifier(
        n_estimators=50,
        max_depth=16,
        min_samples_leaf=2,
        max_features="sqrt",
        class_weight="balanced_subsample",
        bootstrap=True,
        max_samples=0.1,
        n_jobs=2,
        random_state=RANDOM_STATE,
        verbose=1,
    )

    print("Training rows:", len(y_train))
    print("Validation rows:", len(y_val))
    print("Training fraud:", int(y_train.sum()))
    print("Validation fraud:", int(y_val.sum()))

    print("\nFitting model...")
    model.fit(X_train, y_train)

    del X_train, y_train
    gc.collect()

    print("Scoring validation...")
    probabilities = model.predict_proba(X_val)[:, 1]

    precision_values, recall_values, thresholds = precision_recall_curve(
        y_val,
        probabilities,
    )

    f1_values = (
        2 * precision_values[:-1] * recall_values[:-1]
        / (
            precision_values[:-1]
            + recall_values[:-1]
            + 1e-12
        )
    )

    best_index = int(np.argmax(f1_values))
    best_threshold = float(thresholds[best_index])

    predictions = (
        probabilities >= best_threshold
    ).astype(np.uint8)

    metrics = {
        "model": "Random Forest",
        "experiment": experiment["candidate"],
        "feature_schema_version": "1.0.0",
        "candidate": experiment["candidate"],
        "feature_count": len(retained),
        "feature_names": retained,
        "excluded_features": excluded,
        "threshold": best_threshold,
        "validation_average_precision": float(
            average_precision_score(y_val, probabilities)
        ),
        "validation_precision": float(
            precision_score(y_val, predictions, zero_division=0)
        ),
        "validation_recall": float(
            recall_score(y_val, predictions, zero_division=0)
        ),
        "validation_f1": float(
            f1_score(y_val, predictions, zero_division=0)
        ),
        "validation_confusion_matrix": confusion_matrix(
            y_val,
            predictions,
            labels=[0, 1],
        ).tolist(),
        "training_rows": int(train_end - train_start),
        "validation_rows": int(val_end - val_start),
        "training_fraud": int(y[train_start:train_end].sum()),
        "validation_fraud": int(y_val.sum()),
        "n_estimators": 50,
        "max_depth": 16,
        "max_samples": 0.1,
        "min_samples_leaf": 2,
        "max_features": "sqrt",
        "class_weight": "balanced_subsample",
        "n_jobs": 2,
        "random_state": RANDOM_STATE,
    }

    artifact = {
        "model": model,
        "feature_names": retained,
        "feature_schema_version": "1.0.0",
        "threshold": best_threshold,
    }

    model_path = MODELS / experiment["model_file"]
    result_path = RESULTS / experiment["result_file"]

    joblib.dump(artifact, model_path)

    result_path.write_text(
        json.dumps(metrics, indent=2),
        encoding="utf-8",
    )

    print("\nValidation Average Precision:",
          metrics["validation_average_precision"])
    print("Validation Precision:", metrics["validation_precision"])
    print("Validation Recall:", metrics["validation_recall"])
    print("Validation F1:", metrics["validation_f1"])
    print("Threshold:", best_threshold)
    print("Confusion matrix:", metrics["validation_confusion_matrix"])
    print("Model saved:", model_path)
    print("Results saved:", result_path)

    del X_val, y_val, probabilities, predictions, model, artifact
    gc.collect()

    return metrics


def main():
    for path in (X_PATH, Y_PATH, META_PATH):
        if not path.exists():
            raise FileNotFoundError(path)

    MODELS.mkdir(parents=True, exist_ok=True)
    RESULTS.mkdir(parents=True, exist_ok=True)

    metadata = json.loads(
        META_PATH.read_text(encoding="utf-8")
    )

    X = np.load(X_PATH, mmap_mode="r")
    y = np.load(Y_PATH, mmap_mode="r")

    reports = []

    for experiment in EXPERIMENTS:
        report = train_experiment(
            experiment,
            X,
            y,
            metadata,
        )
        reports.append(report)

    print("\n===== RANDOM FOREST ABLATIONS COMPLETE =====")
    print("Both experiments completed successfully.")
    print("Test split was not used.")


if __name__ == "__main__":
    main()
