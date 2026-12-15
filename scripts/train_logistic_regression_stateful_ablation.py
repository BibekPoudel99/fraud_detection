
"""Train Logistic Regression without recipient-side stateful features.

Experiment:
- Start with the frozen 12-feature schema.
- Exclude the two recipient-side stateful features.
- Retain the four balance-consistency features.
- Fit preprocessing on training data only.
- Select the decision threshold on validation data only.
- Never access the test split.
"""

from __future__ import annotations

import gc
import json
import warnings
from pathlib import Path

import joblib
import numpy as np

from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_recall_curve,
    precision_score,
    recall_score,
)
from sklearn.preprocessing import StandardScaler


ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "cache"
MODELS = ROOT / "models"
RESULTS = ROOT / "docs" / "results"

X_PATH = CACHE / "training_X_v1.0.0.npy"
Y_PATH = CACHE / "training_y_v1.0.0.npy"
META_PATH = CACHE / "training_arrays_v1.0.0.json"

TRAIN_TEMP = CACHE / "lr_stateful_train_scaled.tmp.npy"
VAL_TEMP = CACHE / "lr_stateful_validation_scaled.tmp.npy"

MODEL_PATH = MODELS / "logistic_regression_stateful_ablation_v1.0.0.joblib"
RESULT_PATH = RESULTS / "logistic_regression_stateful_ablation_v1.0.0.json"

BATCH_SIZE = 5_000

EXCLUDED_FEATURES = {
    "dest_inbound_transfer_count_24h",
    "dest_has_prior_inbound_transfer",
}

MAX_ITER = 500
TOLERANCE = 0.001


def main() -> None:
    for path in (X_PATH, Y_PATH, META_PATH):
        if not path.exists():
            raise FileNotFoundError(path)

    MODELS.mkdir(parents=True, exist_ok=True)
    RESULTS.mkdir(parents=True, exist_ok=True)

    metadata = json.loads(META_PATH.read_text(encoding="utf-8"))

    X = np.load(X_PATH, mmap_mode="r")
    y = np.load(Y_PATH, mmap_mode="r")

    all_feature_names = metadata["feature_names"]

    missing = EXCLUDED_FEATURES - set(all_feature_names)
    if missing:
        raise ValueError(f"Missing expected features: {sorted(missing)}")

    kept_feature_names = [
        name for name in all_feature_names
        if name not in EXCLUDED_FEATURES
    ]

    if len(kept_feature_names) != 10:
        raise ValueError(
            f"Expected 10 remaining features, got {len(kept_feature_names)}"
        )

    feature_indices = [
        all_feature_names.index(name)
        for name in kept_feature_names
    ]

    train = metadata["split_ranges"]["train"]
    validation = metadata["split_ranges"]["validation"]

    train_start = train["start"]
    train_end = train["end_exclusive"]
    val_start = validation["start"]
    val_end = validation["end_exclusive"]

    X_train_rows = train_end - train_start
    X_val_rows = val_end - val_start

    y_train = np.asarray(y[train_start:train_end])
    y_val = np.asarray(y[val_start:val_end])

    print("===== LOGISTIC REGRESSION STATEFUL ABLATION =====")
    print("Excluded features:")
    for name in sorted(EXCLUDED_FEATURES):
        print(" -", name)

    print("\nRetained features:")
    for name in kept_feature_names:
        print(" -", name)

    print("\nTraining rows:", X_train_rows)
    print("Validation rows:", X_val_rows)
    print("Feature count:", len(kept_feature_names))

    # Select the ten retained columns.
    # The original disk-backed feature arrays remain unchanged.
    scaler = StandardScaler()

    print("\nFitting scaler using training data only...")

    for start in range(train_start, train_end, BATCH_SIZE):
        end = min(start + BATCH_SIZE, train_end)
        batch = np.asarray(X[start:end, feature_indices])
        scaler.partial_fit(batch)

    print("Creating scaled disk-backed arrays...")

    X_train_scaled = np.lib.format.open_memmap(
        TRAIN_TEMP,
        mode="w+",
        dtype=np.float32,
        shape=(X_train_rows, len(kept_feature_names)),
    )

    X_val_scaled = np.lib.format.open_memmap(
        VAL_TEMP,
        mode="w+",
        dtype=np.float32,
        shape=(X_val_rows, len(kept_feature_names)),
    )

    for start in range(train_start, train_end, BATCH_SIZE):
        end = min(start + BATCH_SIZE, train_end)
        output_start = start - train_start
        output_end = end - train_start

        batch = np.asarray(X[start:end, feature_indices])
        X_train_scaled[output_start:output_end] = scaler.transform(batch)

    for start in range(val_start, val_end, BATCH_SIZE):
        end = min(start + BATCH_SIZE, val_end)
        output_start = start - val_start
        output_end = end - val_start

        batch = np.asarray(X[start:end, feature_indices])
        X_val_scaled[output_start:output_end] = scaler.transform(batch)

    X_train_scaled.flush()
    X_val_scaled.flush()

    gc.collect()

    print("\nTraining ablation Logistic Regression...")

    model = LogisticRegression(
        solver="lbfgs",
        class_weight="balanced",
        max_iter=MAX_ITER,
        tol=TOLERANCE,
        random_state=42,
    )

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        model.fit(X_train_scaled, y_train)

    convergence_warnings = [
        str(item.message)
        for item in caught
        if issubclass(item.category, ConvergenceWarning)
    ]

    print("Training complete.")
    print("Iterations:", model.n_iter_.tolist())
    print(
        "Convergence check:",
        "PASS" if not convergence_warnings else "WARNING",
    )

    print("\nScoring validation data...")

    val_probabilities = model.predict_proba(X_val_scaled)[:, 1]

    precision_values, recall_values, thresholds = precision_recall_curve(
        y_val,
        val_probabilities,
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

    predictions = (val_probabilities >= best_threshold).astype(np.uint8)

    average_precision = float(
        average_precision_score(y_val, val_probabilities)
    )
    precision = float(precision_score(y_val, predictions, zero_division=0))
    recall = float(recall_score(y_val, predictions, zero_division=0))
    f1 = float(f1_score(y_val, predictions, zero_division=0))

    matrix = confusion_matrix(
        y_val,
        predictions,
        labels=[0, 1],
    ).tolist()

    metrics = {
        "model": "Logistic Regression Stateful Ablation",
        "experiment": "without_recipient_stateful_features",
        "feature_schema_version": "1.0.0",
        "candidate": "stateful_ablation",
        "excluded_features": sorted(EXCLUDED_FEATURES),
        "retained_features": kept_feature_names,
        "feature_count": len(kept_feature_names),
        "threshold": best_threshold,
        "validation_average_precision": average_precision,
        "validation_precision": precision,
        "validation_recall": recall,
        "validation_f1": f1,
        "validation_confusion_matrix": matrix,
        "training_rows": int(X_train_rows),
        "validation_rows": int(X_val_rows),
        "training_fraud": int(np.sum(y_train)),
        "validation_fraud": int(np.sum(y_val)),
        "class_weight": "balanced",
        "solver": "lbfgs",
        "max_iter": MAX_ITER,
        "tolerance": TOLERANCE,
        "iterations": model.n_iter_.tolist(),
        "convergence_warnings": convergence_warnings,
    }

    artifact = {
        "model": model,
        "scaler": scaler,
        "feature_names": kept_feature_names,
        "excluded_features": sorted(EXCLUDED_FEATURES),
        "feature_schema_version": "1.0.0",
        "threshold": best_threshold,
    }

    joblib.dump(artifact, MODEL_PATH)

    RESULT_PATH.write_text(
        json.dumps(metrics, indent=2),
        encoding="utf-8",
    )

    print("\n===== STATEFUL ABLATION RESULTS =====")
    print(json.dumps(metrics, indent=2))
    print("\nModel saved:", MODEL_PATH)
    print("Results saved:", RESULT_PATH)

    del X_train_scaled
    del X_val_scaled

    if TRAIN_TEMP.exists():
        TRAIN_TEMP.unlink()

    if VAL_TEMP.exists():
        VAL_TEMP.unlink()

    print("\n===== EXPERIMENT COMPLETE =====")


if __name__ == "__main__":
    main()
