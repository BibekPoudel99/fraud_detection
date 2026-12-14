
"""Train Logistic Regression without the balance-consistency feature group."""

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

TRAIN_TEMP = CACHE / "lr_ablation_train_scaled.tmp.npy"
VAL_TEMP = CACHE / "lr_ablation_validation_scaled.tmp.npy"

MODEL_PATH = MODELS / "logistic_regression_ablation_v1.0.0.joblib"
RESULT_PATH = RESULTS / "logistic_regression_ablation_v1.0.0.json"

BATCH_SIZE = 5_000
MAX_ITER = 500

EXCLUDED_FEATURES = {
    "orig_balance_error",
    "dest_balance_error",
    "dest_old_balance_zero",
    "dest_new_balance_zero",
}


def main() -> None:
    MODELS.mkdir(parents=True, exist_ok=True)
    RESULTS.mkdir(parents=True, exist_ok=True)

    for path in (X_PATH, Y_PATH, META_PATH):
        if not path.exists():
            raise FileNotFoundError(path)

    X = np.load(X_PATH, mmap_mode="r")
    y = np.load(Y_PATH, mmap_mode="r")
    metadata = json.loads(META_PATH.read_text(encoding="utf-8"))

    all_feature_names = metadata["feature_names"]

    missing = EXCLUDED_FEATURES - set(all_feature_names)
    if missing:
        raise ValueError(
            f"Expected ablation features are missing: {sorted(missing)}"
        )

    kept_feature_names = [
        name for name in all_feature_names
        if name not in EXCLUDED_FEATURES
    ]

    feature_indices = [
        all_feature_names.index(name)
        for name in kept_feature_names
    ]

    if len(kept_feature_names) != 8:
        raise ValueError(
            f"Expected 8 remaining features, got {len(kept_feature_names)}"
        )

    splits = metadata["split_ranges"]
    train = splits["train"]
    validation = splits["validation"]

    train_start = train["start"]
    train_end = train["end_exclusive"]
    val_start = validation["start"]
    val_end = validation["end_exclusive"]

    print("===== LOGISTIC REGRESSION ABLATION =====")
    print("Excluded features:")
    for name in sorted(EXCLUDED_FEATURES):
        print(" -", name)

    print("\nRetained features:")
    for name in kept_feature_names:
        print(" -", name)

    print("\nTraining rows:", train["rows"])
    print("Validation rows:", validation["rows"])
    print("Feature count:", len(kept_feature_names))

    print("\nFitting scaler using training data only...")

    scaler = StandardScaler()

    for start in range(train_start, train_end, BATCH_SIZE):
        end = min(start + BATCH_SIZE, train_end)
        batch = X[start:end, feature_indices]
        scaler.partial_fit(batch)

    print("Creating scaled disk-backed arrays...")

    X_train = np.lib.format.open_memmap(
        TRAIN_TEMP,
        mode="w+",
        dtype=np.float32,
        shape=(train["rows"], len(feature_indices)),
    )

    X_val = np.lib.format.open_memmap(
        VAL_TEMP,
        mode="w+",
        dtype=np.float32,
        shape=(validation["rows"], len(feature_indices)),
    )

    try:
        for start in range(train_start, train_end, BATCH_SIZE):
            end = min(start + BATCH_SIZE, train_end)

            batch = X[start:end, feature_indices]
            scaled = scaler.transform(batch)

            X_train[
                start - train_start:end - train_start
            ] = scaled.astype(np.float32)

        for start in range(val_start, val_end, BATCH_SIZE):
            end = min(start + BATCH_SIZE, val_end)

            batch = X[start:end, feature_indices]
            scaled = scaler.transform(batch)

            X_val[
                start - val_start:end - val_start
            ] = scaled.astype(np.float32)

        X_train.flush()
        X_val.flush()

        y_train = np.asarray(y[train_start:train_end])
        y_val = np.asarray(y[val_start:val_end])

        print("\nTraining ablation Logistic Regression...")
        print("Solver: lbfgs")
        print("Class weighting: balanced")
        print("Maximum iterations:", MAX_ITER)

        model = LogisticRegression(
            solver="lbfgs",
            class_weight="balanced",
            max_iter=MAX_ITER,
            tol=1e-3,
            random_state=42,
        )

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", ConvergenceWarning)
            model.fit(X_train, y_train)

        convergence_warnings = [
            str(w.message)
            for w in caught
            if issubclass(w.category, ConvergenceWarning)
        ]

        print("Training complete.")
        print("Iterations:", model.n_iter_.tolist())

        if convergence_warnings:
            print("WARNING: Model did not converge.")
        else:
            print("Convergence check: PASS")

        print("\nScoring validation data...")

        probabilities = np.empty(
            validation["rows"],
            dtype=np.float32,
        )

        for start in range(0, validation["rows"], BATCH_SIZE):
            end = min(start + BATCH_SIZE, validation["rows"])

            probabilities[start:end] = model.predict_proba(
                X_val[start:end]
            )[:, 1]

        precision, recall, thresholds = precision_recall_curve(
            y_val,
            probabilities,
        )

        f1_values = (
            2 * precision[:-1] * recall[:-1]
            / (precision[:-1] + recall[:-1] + 1e-12)
        )

        best_index = int(np.argmax(f1_values))
        best_threshold = float(thresholds[best_index])

        predictions = (
            probabilities >= best_threshold
        ).astype(np.uint8)

        metrics = {
            "model": "Logistic Regression Ablation",
            "experiment": "without_balance_consistency_group",
            "feature_schema_version": "1.0.0",
            "candidate": "ablation",
            "excluded_features": sorted(EXCLUDED_FEATURES),
            "retained_features": kept_feature_names,
            "feature_count": len(kept_feature_names),
            "threshold": best_threshold,
            "validation_average_precision": float(
                average_precision_score(y_val, probabilities)
            ),
            "validation_precision": float(
                precision_score(
                    y_val, predictions, zero_division=0
                )
            ),
            "validation_recall": float(
                recall_score(
                    y_val, predictions, zero_division=0
                )
            ),
            "validation_f1": float(
                f1_score(
                    y_val, predictions, zero_division=0
                )
            ),
            "validation_confusion_matrix": confusion_matrix(
                y_val, predictions
            ).tolist(),
            "training_rows": int(train["rows"]),
            "validation_rows": int(validation["rows"]),
            "training_fraud": int(y_train.sum()),
            "validation_fraud": int(y_val.sum()),
            "class_weight": "balanced",
            "solver": "lbfgs",
            "max_iter": MAX_ITER,
            "tolerance": 1e-3,
            "iterations": model.n_iter_.tolist(),
            "convergence_warnings": convergence_warnings,
        }

        joblib.dump(
            {
                "model": model,
                "scaler": scaler,
                "feature_names": kept_feature_names,
                "excluded_features": sorted(EXCLUDED_FEATURES),
                "feature_schema_version": "1.0.0",
                "threshold": best_threshold,
            },
            MODEL_PATH,
        )

        RESULT_PATH.write_text(
            json.dumps(metrics, indent=2),
            encoding="utf-8",
        )

        print("\n===== ABLATION RESULTS =====")
        print(json.dumps(metrics, indent=2))
        print("\nModel saved:", MODEL_PATH)
        print("Results saved:", RESULT_PATH)

    finally:
        del X_train
        del X_val
        gc.collect()

        if TRAIN_TEMP.exists():
            TRAIN_TEMP.unlink()

        if VAL_TEMP.exists():
            VAL_TEMP.unlink()


if __name__ == "__main__":
    main()
