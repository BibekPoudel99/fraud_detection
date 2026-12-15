import gc
import hashlib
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

MODEL_PATH = MODELS / "random_forest_ablation_v1.0.0.joblib"
VALIDATION_PATH = RESULTS / "random_forest_ablation_v1.0.0.json"
OUTPUT_PATH = RESULTS / "random_forest_replay_evaluation_v1.0.0.json"


def sha256_file(path):
    digest = hashlib.sha256()

    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)

    return digest.hexdigest()


def main():
    metadata = json.loads(
        (CACHE / "training_arrays_v1.0.0.json").read_text(
            encoding="utf-8"
        )
    )

    split_metadata = json.loads(
        (ROOT / "docs" / "split_boundaries.json").read_text(
            encoding="utf-8"
        )
    )

    validation = json.loads(
        VALIDATION_PATH.read_text(encoding="utf-8")
    )

    artifact = joblib.load(MODEL_PATH)

    X = np.load(CACHE / "training_X_v1.0.0.npy", mmap_mode="r")
    y = np.load(CACHE / "training_y_v1.0.0.npy", mmap_mode="r")

    replay = metadata["split_ranges"]["replay"]
    start = replay["start"]
    end = replay["end_exclusive"]

    feature_names = artifact["feature_names"]
    threshold = float(validation["threshold"])

    if len(feature_names) != 8:
        raise RuntimeError(
            f"Expected frozen 8-feature model, got {len(feature_names)}"
        )

    if float(artifact["threshold"]) != threshold:
        raise RuntimeError(
            "Artifact threshold differs from validation report."
        )

    if artifact["feature_schema_version"] != metadata["feature_schema_version"]:
        raise RuntimeError("Feature schema version mismatch.")

    indices = [
        metadata["feature_names"].index(name)
        for name in feature_names
    ]

    y_replay = np.asarray(y[start:end], dtype=np.uint8)

    expected = split_metadata["splits"]["replay"]

    if len(y_replay) != expected["scoped_rows"]:
        raise RuntimeError("Replay row count does not match split metadata.")

    if int(y_replay.sum()) != expected["fraud"]:
        raise RuntimeError("Replay fraud count does not match split metadata.")

    print("===== FROZEN REPLAY EVALUATION =====")
    print("Candidate: Eight-feature balance ablation")
    print("Artifact:", MODEL_PATH.name)
    print("Artifact SHA-256:", sha256_file(MODEL_PATH))
    print("Feature count:", len(feature_names))
    print("Features:", feature_names)
    print("Threshold from validation:", threshold)
    print("Replay rows:", len(y_replay))
    print("Replay fraud:", int(y_replay.sum()))

    X_replay = np.asarray(
        X[start:end, indices],
        dtype=np.float32,
    )

    model = artifact["model"]

    probabilities = model.predict_proba(X_replay)[:, 1]
    predictions = (probabilities >= threshold).astype(np.uint8)

    matrix = confusion_matrix(
        y_replay,
        predictions,
        labels=[0, 1],
    )

    report = {
        "model": "Random Forest",
        "experiment": "frozen_balance_ablation",
        "evaluation": "chronological_replay",
        "evaluation_note": (
            "Candidate selected after diagnostic test comparisons. "
            "Replay was not used for training or threshold selection. "
            "Results are an evaluation of this frozen candidate, not "
            "an unbiased comparison of all candidate models."
        ),
        "feature_schema_version": metadata["feature_schema_version"],
        "feature_count": len(feature_names),
        "feature_names": feature_names,
        "threshold_from_validation": threshold,
        "model_artifact": MODEL_PATH.name,
        "model_artifact_sha256": sha256_file(MODEL_PATH),
        "replay_rows": len(y_replay),
        "replay_fraud": int(y_replay.sum()),
        "replay_average_precision": float(
            average_precision_score(y_replay, probabilities)
        ),
        "replay_precision": float(
            precision_score(y_replay, predictions, zero_division=0)
        ),
        "replay_recall": float(
            recall_score(y_replay, predictions, zero_division=0)
        ),
        "replay_f1": float(
            f1_score(y_replay, predictions, zero_division=0)
        ),
        "replay_confusion_matrix": matrix.tolist(),
        "true_negatives": int(matrix[0, 0]),
        "false_positives": int(matrix[0, 1]),
        "false_negatives": int(matrix[1, 0]),
        "true_positives": int(matrix[1, 1]),
        "minimum_fraud_probability": float(
            probabilities[y_replay == 1].min()
        ),
        "maximum_legitimate_probability": float(
            probabilities[y_replay == 0].max()
        ),
    }

    RESULTS.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )

    print("\n===== REPLAY RESULTS =====")
    print(json.dumps(report, indent=2))
    print("\nSaved:", OUTPUT_PATH)

    del X_replay, y_replay, probabilities, predictions
    del model, artifact, X, y
    gc.collect()


if __name__ == "__main__":
    main()
