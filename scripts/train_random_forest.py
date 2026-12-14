
"""Train a memory-conscious Random Forest baseline."""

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

MODEL_PATH = MODELS / "random_forest_v1.0.0.joblib"
RESULT_PATH = RESULTS / "random_forest_v1.0.0.json"

N_ESTIMATORS = 50
MAX_DEPTH = 16
MAX_SAMPLES = 0.1
N_JOBS = 2
RANDOM_STATE = 42


def main():
    for path in (X_PATH, Y_PATH, META_PATH):
        if not path.exists():
            raise FileNotFoundError(path)

    MODELS.mkdir(parents=True, exist_ok=True)
    RESULTS.mkdir(parents=True, exist_ok=True)

    metadata = json.loads(META_PATH.read_text(encoding="utf-8"))

    X = np.load(X_PATH, mmap_mode="r")
    y = np.load(Y_PATH, mmap_mode="r")

    feature_names = metadata["feature_names"]

    train = metadata["split_ranges"]["train"]
    validation = metadata["split_ranges"]["validation"]

    train_start = train["start"]
    train_end = train["end_exclusive"]
    val_start = validation["start"]
    val_end = validation["end_exclusive"]

    print("===== RANDOM FOREST TRAINING =====")
    print("Feature schema:", metadata.get("feature_schema_version", "1.0.0"))
    print("Features:", len(feature_names))
    print("Training rows:", train_end - train_start)
    print("Validation rows:", val_end - val_start)

    # Materialize only training and validation partitions.
    # The test partition is never accessed.
    X_train = np.asarray(X[train_start:train_end], dtype=np.float32)
    y_train = np.asarray(y[train_start:train_end], dtype=np.uint8)

    X_val = np.asarray(X[val_start:val_end], dtype=np.float32)
    y_val = np.asarray(y[val_start:val_end], dtype=np.uint8)

    print("Training fraud cases:", int(y_train.sum()))
    print("Validation fraud cases:", int(y_val.sum()))

    model = RandomForestClassifier(
        n_estimators=N_ESTIMATORS,
        max_depth=MAX_DEPTH,
        min_samples_leaf=2,
        max_features="sqrt",
        class_weight="balanced_subsample",
        bootstrap=True,
        max_samples=MAX_SAMPLES,
        n_jobs=N_JOBS,
        random_state=RANDOM_STATE,
        verbose=1,
    )

    print("\nFitting Random Forest...")
    model.fit(X_train, y_train)

    print("\nTraining complete.")
    print("Trees:", len(model.estimators_))

    del X_train, y_train
    gc.collect()

    print("\nScoring validation data...")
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

    predictions = (probabilities >= best_threshold).astype(np.uint8)

    metrics = {
        "model": "Random Forest",
        "experiment": "full_12_features",
        "feature_schema_version": "1.0.0",
        "candidate": "baseline",
        "feature_count": len(feature_names),
        "feature_names": feature_names,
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
        "training_fraud": int(np.sum(y[train_start:train_end])),
        "validation_fraud": int(y_val.sum()),
        "n_estimators": N_ESTIMATORS,
        "max_depth": MAX_DEPTH,
        "max_samples": MAX_SAMPLES,
        "min_samples_leaf": 2,
        "max_features": "sqrt",
        "class_weight": "balanced_subsample",
        "n_jobs": N_JOBS,
        "random_state": RANDOM_STATE,
    }

    artifact = {
        "model": model,
        "feature_names": feature_names,
        "feature_schema_version": "1.0.0",
        "threshold": best_threshold,
    }

    joblib.dump(artifact, MODEL_PATH)

    RESULT_PATH.write_text(
        json.dumps(metrics, indent=2),
        encoding="utf-8",
    )

    print("\n===== RANDOM FOREST RESULTS =====")
    print(json.dumps(metrics, indent=2))
    print("\nModel saved:", MODEL_PATH)
    print("Results saved:", RESULT_PATH)

    del X_val, y_val, probabilities, predictions
    gc.collect()

    print("\n===== RANDOM FOREST EXPERIMENT COMPLETE =====")


if __name__ == "__main__":
    main()
