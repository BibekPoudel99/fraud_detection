
"""Inspect recipient-side stateful feature distributions on the training split."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "cache"
RESULTS = ROOT / "docs" / "results"

X_PATH = CACHE / "training_X_v1.0.0.npy"
Y_PATH = CACHE / "training_y_v1.0.0.npy"
META_PATH = CACHE / "training_arrays_v1.0.0.json"

OUTPUT_PATH = RESULTS / "stateful_feature_distributions_v1.0.0.json"

FEATURES = [
    "dest_inbound_transfer_count_24h",
    "dest_has_prior_inbound_transfer",
]

BATCH_SIZE = 50_000


def summarize(values: np.ndarray) -> dict:
    values = np.asarray(values)

    return {
        "rows": int(values.size),
        "nonzero_rows": int(np.count_nonzero(values)),
        "zero_rows": int(np.count_nonzero(values == 0)),
        "nonzero_rate": float(np.mean(values != 0)),
        "mean": float(np.mean(values)),
        "median": float(np.median(values)),
        "maximum": float(np.max(values)),
        "percentiles": {
            "50": float(np.percentile(values, 50)),
            "90": float(np.percentile(values, 90)),
            "95": float(np.percentile(values, 95)),
            "99": float(np.percentile(values, 99)),
        },
    }


def main() -> None:
    for path in (X_PATH, Y_PATH, META_PATH):
        if not path.exists():
            raise FileNotFoundError(path)

    X = np.load(X_PATH, mmap_mode="r")
    y = np.load(Y_PATH, mmap_mode="r")
    metadata = json.loads(META_PATH.read_text(encoding="utf-8"))

    feature_names = metadata["feature_names"]
    train = metadata["split_ranges"]["train"]

    indices = {
        name: feature_names.index(name)
        for name in FEATURES
    }

    start = train["start"]
    end = train["end_exclusive"]
    rows = train["rows"]

    fraud_values = {
        name: [] for name in FEATURES
    }
    legitimate_values = {
        name: [] for name in FEATURES
    }

    print("===== STATEFUL FEATURE DISTRIBUTIONS =====")
    print("Training rows:", rows)
    print("Training split only; validation/test are not included.")

    for batch_start in range(start, end, BATCH_SIZE):
        batch_end = min(batch_start + BATCH_SIZE, end)

        labels = np.asarray(y[batch_start:batch_end])

        for name, column_index in indices.items():
            values = np.asarray(
                X[batch_start:batch_end, column_index]
            )

            fraud_values[name].append(values[labels == 1])
            legitimate_values[name].append(values[labels == 0])

    report = {
        "feature_schema_version": "1.0.0",
        "split": "train",
        "training_rows": int(rows),
        "features": {},
    }

    for name in FEATURES:
        fraud = np.concatenate(fraud_values[name])
        legitimate = np.concatenate(legitimate_values[name])
        combined = np.concatenate((fraud, legitimate))

        report["features"][name] = {
            "overall": summarize(combined),
            "fraud": summarize(fraud),
            "legitimate": summarize(legitimate),
        }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )

    for name in FEATURES:
        result = report["features"][name]

        print("\nFeature:", name)

        for group in ("overall", "fraud", "legitimate"):
            stats = result[group]

            print(f"\n{group.upper()}:")
            print("Rows:", stats["rows"])
            print("Nonzero rows:", stats["nonzero_rows"])
            print("Nonzero rate:", round(stats["nonzero_rate"], 6))
            print("Mean:", round(stats["mean"], 6))
            print("Median:", round(stats["median"], 6))
            print("Maximum:", round(stats["maximum"], 6))
            print("Percentiles:", stats["percentiles"])

    print("\n===== INSPECTION COMPLETE =====")
    print("Results saved:", OUTPUT_PATH)


if __name__ == "__main__":
    main()
