
"""Audit individual feature predictiveness on train and validation splits."""

import json
from pathlib import Path

import numpy as np
from sklearn.metrics import average_precision_score

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "cache"

X = np.load(CACHE / "training_X_v1.0.0.npy", mmap_mode="r")
y = np.load(CACHE / "training_y_v1.0.0.npy", mmap_mode="r")

metadata = json.loads(
    (CACHE / "training_arrays_v1.0.0.json").read_text(encoding="utf-8")
)

FEATURES = metadata["feature_names"]

SPLITS = {
    "TRAIN": metadata["split_ranges"]["train"],
    "VALIDATION": metadata["split_ranges"]["validation"],
}


def describe(values):
    return {
        "mean": float(np.mean(values)),
        "median": float(np.median(values)),
        "p05": float(np.percentile(values, 5)),
        "p95": float(np.percentile(values, 95)),
        "min": float(np.min(values)),
        "max": float(np.max(values)),
    }


def main():
    reports = []

    for split_name, bounds in SPLITS.items():
        start = bounds["start"]
        end = bounds["end_exclusive"]

        labels = np.asarray(y[start:end], dtype=np.uint8)

        fraud_mask = labels == 1
        legit_mask = labels == 0

        print("\n" + "=" * 90)
        print(split_name)
        print("Rows:", len(labels))
        print("Fraud:", int(fraud_mask.sum()))
        print("Legitimate:", int(legit_mask.sum()))
        print("=" * 90)

        split_reports = []

        for index, feature in enumerate(FEATURES):
            values = np.asarray(
                X[start:end, index],
                dtype=np.float32,
            )

            fraud_values = values[fraud_mask]
            legit_values = values[legit_mask]

            ap = float(average_precision_score(labels, values))

            # Also test the reverse direction: smaller values may
            # be more associated with fraud for some features.
            reverse_ap = float(
                average_precision_score(labels, -values)
            )

            report = {
                "feature": feature,
                "average_precision": ap,
                "reverse_average_precision": reverse_ap,
                "fraud": describe(fraud_values),
                "legitimate": describe(legit_values),
            }

            split_reports.append(report)

            print(f"\n{feature}")
            print(f"  AP (higher = more fraud): {ap:.6f}")
            print(f"  AP (lower = more fraud):  {reverse_ap:.6f}")
            print("  Fraud:", report["fraud"])
            print("  Legitimate:", report["legitimate"])

            del values, fraud_values, legit_values

        split_reports.sort(
            key=lambda item: max(
                item["average_precision"],
                item["reverse_average_precision"],
            ),
            reverse=True,
        )

        print("\nTOP FEATURES BY SINGLE-FEATURE AP")
        for item in split_reports[:6]:
            print(
                item["feature"],
                "higher AP =", round(item["average_precision"], 6),
                "lower AP =", round(item["reverse_average_precision"], 6),
            )

        reports.append({
            "split": split_name,
            "features": split_reports,
        })

    output = CACHE / "feature_predictiveness_audit_v1.0.0.json"
    output.write_text(
        json.dumps(reports, indent=2),
        encoding="utf-8",
    )

    print("\nAudit saved:", output)
    print("===== FEATURE AUDIT COMPLETE =====")


if __name__ == "__main__":
    main()
