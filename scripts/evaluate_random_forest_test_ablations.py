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

EXPERIMENTS = [
    {
        "name": "Full Random Forest",
        "model": "random_forest_v1.0.0.joblib",
        "result": "random_forest_v1.0.0.json",
    },
    {
        "name": "Without balance-consistency",
        "model": "random_forest_ablation_v1.0.0.joblib",
        "result": "random_forest_ablation_v1.0.0.json",
    },
    {
        "name": "Without stateful features",
        "model": "random_forest_stateful_ablation_v1.0.0.joblib",
        "result": "random_forest_stateful_ablation_v1.0.0.json",
    },
]


def main():
    metadata = json.loads(
        (CACHE / "training_arrays_v1.0.0.json").read_text(encoding="utf-8")
    )

    X = np.load(CACHE / "training_X_v1.0.0.npy", mmap_mode="r")
    y = np.load(CACHE / "training_y_v1.0.0.npy", mmap_mode="r")

    test = metadata["split_ranges"]["test"]
    start = test["start"]
    end = test["end_exclusive"]

    y_test = np.asarray(y[start:end], dtype=np.uint8)

    print("===== CHRONOLOGICAL TEST ABLATION COMPARISON =====")
    print("Test rows:", len(y_test))
    print("Test fraud:", int(y_test.sum()))

    reports = []

    for experiment in EXPERIMENTS:
        print("\n" + "=" * 65)
        print(experiment["name"])
        print("=" * 65)

        model_path = MODELS / experiment["model"]
        result_path = RESULTS / experiment["result"]

        if not model_path.exists() or not result_path.exists():
            raise FileNotFoundError(
                f"Missing experiment artifact or result: {experiment}"
            )

        artifact = joblib.load(model_path)
        validation_result = json.loads(
            result_path.read_text(encoding="utf-8")
        )

        model = artifact["model"]
        feature_names = artifact["feature_names"]
        threshold = float(validation_result["threshold"])

        indices = [
            metadata["feature_names"].index(name)
            for name in feature_names
        ]

        X_test = np.asarray(
            X[start:end, indices],
            dtype=np.float32,
        )

        probabilities = model.predict_proba(X_test)[:, 1]
        predictions = (probabilities >= threshold).astype(np.uint8)

        matrix = confusion_matrix(
            y_test,
            predictions,
            labels=[0, 1],
        )

        report = {
            "experiment": experiment["name"],
            "feature_count": len(feature_names),
            "threshold_from_validation": threshold,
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
            "true_negatives": int(matrix[0, 0]),
            "false_positives": int(matrix[0, 1]),
            "false_negatives": int(matrix[1, 0]),
            "true_positives": int(matrix[1, 1]),
        }

        reports.append(report)
        print(json.dumps(report, indent=2))

        del X_test, probabilities, predictions, model, artifact
        gc.collect()

    output_path = RESULTS / "random_forest_test_ablation_comparison_v1.0.0.json"
    output_path.write_text(
        json.dumps(reports, indent=2),
        encoding="utf-8",
    )

    print("\n===== COMPARISON COMPLETE =====")
    print("Saved:", output_path)


if __name__ == "__main__":
    main()
