
"""Inspect Random Forest validation separation and feature importance."""

import json
from pathlib import Path

import joblib
import numpy as np
from sklearn.metrics import average_precision_score

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "cache"
MODELS = ROOT / "models"
RESULTS = ROOT / "docs" / "results"

X = np.load(CACHE / "training_X_v1.0.0.npy", mmap_mode="r")
y = np.load(CACHE / "training_y_v1.0.0.npy", mmap_mode="r")

metadata = json.loads(
    (CACHE / "training_arrays_v1.0.0.json").read_text(encoding="utf-8")
)

validation = metadata["split_ranges"]["validation"]
start = validation["start"]
end = validation["end_exclusive"]

y_val = np.asarray(y[start:end], dtype=np.uint8)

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
    print("===== RANDOM FOREST VALIDATION DIAGNOSTICS =====")
    print("Validation rows:", len(y_val))
    print("Validation fraud:", int(y_val.sum()))

    for experiment in EXPERIMENTS:
        print("\n" + "=" * 65)
        print(experiment["name"])
        print("=" * 65)

        artifact = joblib.load(MODELS / experiment["model"])
        metrics = json.loads(
            (RESULTS / experiment["result"]).read_text(encoding="utf-8")
        )

        model = artifact["model"]
        feature_names = artifact["feature_names"]
        threshold = float(metrics["threshold"])

        indices = [
            metadata["feature_names"].index(name)
            for name in feature_names
        ]

        X_val = np.asarray(
            X[start:end, indices],
            dtype=np.float32,
        )

        probabilities = model.predict_proba(X_val)[:, 1]

        legitimate_scores = probabilities[y_val == 0]
        fraud_scores = probabilities[y_val == 1]

        max_legitimate = float(legitimate_scores.max())
        min_fraud = float(fraud_scores.min())

        print("Feature count:", len(feature_names))
        print("Validation AP:", average_precision_score(y_val, probabilities))
        print("Stored threshold:", threshold)

        print("\nProbability separation:")
        print("Highest legitimate score:", max_legitimate)
        print("Lowest fraud score:", min_fraud)
        print("Separation margin:", min_fraud - max_legitimate)

        if max_legitimate < min_fraud:
            print("Result: COMPLETE SCORE SEPARATION")
        else:
            print("Result: SCORE RANGES OVERLAP")

        print("\nTop feature importances:")
        importances = sorted(
            zip(feature_names, model.feature_importances_),
            key=lambda item: item[1],
            reverse=True,
        )

        for name, importance in importances:
            print(f"{name:40s} {importance:.6f}")

        del X_val, probabilities, legitimate_scores, fraud_scores
        del model, artifact

    print("\n===== DIAGNOSTICS COMPLETE =====")


if __name__ == "__main__":
    main()
