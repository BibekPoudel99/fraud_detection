
"""Compare full and ablation Logistic Regression experiments.

Feature counts are explicitly defined because the original full-model
metrics JSON does not contain feature_count or retained_features.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "docs" / "results"

EXPERIMENTS = [
    {
        "name": "Full Logistic Regression",
        "file": "logistic_regression_v1.0.0_v3.json",
        "expected_features": 12,
    },
    {
        "name": "Without balance-consistency group",
        "file": "logistic_regression_ablation_v1.0.0.json",
        "expected_features": 8,
    },
    {
        "name": "Without stateful group",
        "file": "logistic_regression_stateful_ablation_v1.0.0.json",
        "expected_features": 10,
    },
]

REQUIRED_METRICS = [
    "validation_average_precision",
    "validation_precision",
    "validation_recall",
    "validation_f1",
    "threshold",
]


def main():
    reports = []

    for experiment in EXPERIMENTS:
        path = RESULTS / experiment["file"]

        if not path.exists():
            raise FileNotFoundError(f"Missing results file: {path}")

        data = json.loads(path.read_text(encoding="utf-8"))

        missing = [
            key for key in REQUIRED_METRICS
            if key not in data
        ]

        if missing:
            raise ValueError(
                f"{path.name} is missing metrics: {missing}"
            )

        # Check recorded feature count when the JSON provides it.
        recorded_count = data.get("feature_count")

        if recorded_count is not None:
            if int(recorded_count) != experiment["expected_features"]:
                raise ValueError(
                    f"{path.name}: expected "
                    f"{experiment['expected_features']} features, "
                    f"but JSON records {recorded_count}."
                )

        reports.append({
            "experiment": experiment["name"],
            "result_file": experiment["file"],
            "features": experiment["expected_features"],
            "average_precision": data["validation_average_precision"],
            "precision": data["validation_precision"],
            "recall": data["validation_recall"],
            "f1": data["validation_f1"],
            "threshold": data["threshold"],
            "converged": not bool(
                data.get("convergence_warnings", [])
            ),
        })

    print("\n===== LOGISTIC REGRESSION COMPARISON =====")

    header = (
        f"{'Experiment':38} {'Features':>8} {'AP':>10} "
        f"{'Precision':>10} {'Recall':>10} {'F1':>10}"
    )
    print(header)
    print("-" * len(header))

    for item in reports:
        print(
            f"{item['experiment']:38} "
            f"{item['features']:>8} "
            f"{item['average_precision']:>10.6f} "
            f"{item['precision']:>10.6f} "
            f"{item['recall']:>10.6f} "
            f"{item['f1']:>10.6f}"
        )

    output = RESULTS / "logistic_regression_comparison_v1.0.0.json"

    output.write_text(
        json.dumps(reports, indent=2),
        encoding="utf-8",
    )

    print("\nThresholds:")
    for item in reports:
        print(
            f"{item['experiment']}: "
            f"{item['threshold']:.8f}"
        )

    print("\nConvergence:")
    for item in reports:
        print(
            f"{item['experiment']}: "
            f"{'PASS' if item['converged'] else 'WARNING'}"
        )

    print("\nComparison saved:", output)
    print("===== COMPARISON COMPLETE =====")


if __name__ == "__main__":
    main()
