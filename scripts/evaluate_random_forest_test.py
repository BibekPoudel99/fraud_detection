"""Evaluate the existing Random Forest on the untouched chronological test split."""

from __future__ import annotations

import gc
import json
from pathlib import Path

import joblib
import numpy as np
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    f1_score,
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
OUTPUT_PATH = RESULTS / "random_forest_test_evaluation_v1.0.0.json"


def main() -> None:
    metadata = json.loads(META_PATH.read_text(encoding="utf-8"))
    artifact = joblib.load(MODEL_PATH)

    X = np.load(X_PATH, mmap_mode="r")
    y = np.load(Y_PATH, mmap_mode="r")

    test = metadata["split_ranges"]["test"]
    start = test["start"]
    end = test["end_exclusive"]

    feature_names = artifact["feature_names"]
    indices = [metadata["feature_names"].index(name) for name in feature_names]

    threshold = float(artifact["threshold"])
    model = artifact["model"]

    print("===== UNTOUCHED TEST EVALUATION =====")
    print("Test rows:", end - start)
    print("Test fraud:", int(np.sum(y[start:end])))
    print("Features:", len(feature_names))
    print("Threshold:", threshold)

    X_test = np.asarray(X[start:end, indices], dtype=np.float32)
    y_test = np.asarray(y[start:end], dtype=np.uint8)

    probabilities = model.predict_proba(X_test)[:, 1]
    predictions = (probabilities >= threshold).astype(np.uint8)

    matrix = confusion_matrix(y_test, predictions, labels=[0, 1])

    report = {
        "model": "Random Forest",
        "evaluation": "untouched_chronological_test",
        "feature_schema_version": metadata["feature_schema_version"],
        "feature_count": len(feature_names),
        "feature_names": feature_names,
        "threshold": threshold,
        "test_rows": len(y_test),
        "test_fraud": int(y_test.sum()),
        "test_average_precision": float(
            average_precision_score(y_test, probabilities)
        ),
        "test_precision": float(
            precision_score(y_test, predictions, zero_division=0)
        ),
        "test_recall": float(
            recall_score(y_test, predictions, zero_division=0)
        ),
        "test_f1": float(
            f1_score(y_test, predictions, zero_division=0)
        ),
        "test_confusion_matrix": matrix.tolist(),
        "true_negatives": int(matrix[0, 0]),
        "false_positives": int(matrix[0, 1]),
        "false_negatives": int(matrix[1, 0]),
        "true_positives": int(matrix[1, 1]),
        "minimum_fraud_probability": float(probabilities[y_test == 1].min()),
        "maximum_legitimate_probability": float(probabilities[y_test == 0].max()),
    }

    RESULTS.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("\n===== TEST RESULTS =====")
    print(json.dumps(report, indent=2))
    print("\nReport saved:", OUTPUT_PATH)

    del X_test, y_test, probabilities, predictions, model, artifact
    gc.collect()


if __name__ == "__main__":
    main()
