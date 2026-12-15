
"""Convert labelled Parquet data into disk-backed NumPy arrays."""

from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq


ROOT = Path(__file__).resolve().parent.parent
INPUT = ROOT / "data" / "cache" / "training_dataset_v1.0.0.parquet"
CACHE = ROOT / "data" / "cache"

X_TEMP = CACHE / "training_X_v1.0.0.tmp.npy"
Y_TEMP = CACHE / "training_y_v1.0.0.tmp.npy"
X_OUTPUT = CACHE / "training_X_v1.0.0.npy"
Y_OUTPUT = CACHE / "training_y_v1.0.0.npy"
META_OUTPUT = CACHE / "training_arrays_v1.0.0.json"

BATCH_SIZE = 5_000

SPLIT_COUNTS = {
    "train": 1_938_484,
    "validation": 423_848,
    "test": 274_283,
    "replay": 133_794,
}


def main() -> None:
    if not INPUT.exists():
        raise FileNotFoundError(INPUT)

    parquet = pq.ParquetFile(INPUT)

    feature_names = [
        name for name in parquet.schema_arrow.names
        if name != "isFraud"
    ]

    total_rows = parquet.metadata.num_rows
    expected_rows = sum(SPLIT_COUNTS.values())

    if total_rows != expected_rows:
        raise ValueError(
            f"Expected {expected_rows:,} rows, got {total_rows:,}."
        )

    print("Rows:", total_rows)
    print("Features:", len(feature_names))
    print("Creating disk-backed arrays...")

    X = np.lib.format.open_memmap(
        X_TEMP,
        mode="w+",
        dtype=np.float32,
        shape=(total_rows, len(feature_names)),
    )

    y = np.lib.format.open_memmap(
        Y_TEMP,
        mode="w+",
        dtype=np.uint8,
        shape=(total_rows,),
    )

    offset = 0
    fraud_total = 0

    try:
        for batch_number, batch in enumerate(
            parquet.iter_batches(batch_size=BATCH_SIZE),
            start=1,
        ):
            columns = [
                batch.column(batch.schema.get_field_index(name))
                .to_numpy(zero_copy_only=False)
                for name in feature_names
            ]

            features = np.column_stack(columns).astype(
                np.float32,
                copy=False,
            )

            labels = batch.column(
                batch.schema.get_field_index("isFraud")
            ).to_numpy(zero_copy_only=False)

            if not np.isfinite(features).all():
                raise ValueError(
                    f"Non-finite feature value in batch {batch_number}."
                )

            if not np.isin(labels, [0, 1]).all():
                raise ValueError(
                    f"Invalid label in batch {batch_number}."
                )

            end = offset + len(labels)

            X[offset:end] = features
            y[offset:end] = labels

            fraud_total += int(labels.sum())
            offset = end

            if batch_number % 100 == 0:
                print(f"Processed {offset:,} / {total_rows:,}")

        if offset != total_rows:
            raise ValueError("Output row count mismatch.")

        X.flush()
        y.flush()

    finally:
        del X
        del y

    if fraud_total != 8_213:
        raise ValueError(
            f"Expected 8,213 fraud labels, got {fraud_total}."
        )

    os.replace(X_TEMP, X_OUTPUT)
    os.replace(Y_TEMP, Y_OUTPUT)

    split_ranges = {}
    start = 0

    for name, count in SPLIT_COUNTS.items():
        end = start + count
        split_ranges[name] = {
            "start": start,
            "end_exclusive": end,
            "rows": count,
        }
        start = end

    metadata = {
        "feature_schema_version": "1.0.0",
        "feature_names": feature_names,
        "total_rows": total_rows,
        "fraud_labels": fraud_total,
        "feature_dtype": "float32",
        "label_dtype": "uint8",
        "split_ranges": split_ranges,
    }

    META_OUTPUT.write_text(
        json.dumps(metadata, indent=2),
        encoding="utf-8",
    )

    print("\n===== TRAINING ARRAYS COMPLETE =====")
    print("Features:", X_OUTPUT)
    print("Labels:", Y_OUTPUT)
    print("Metadata:", META_OUTPUT)
    print("Feature size (MB):", round(X_OUTPUT.stat().st_size / 1_000_000, 2))
    print("Label size (MB):", round(Y_OUTPUT.stat().st_size / 1_000_000, 2))
    print("Fraud labels:", fraud_total)
    print("\nSplit ranges:")

    for name, bounds in split_ranges.items():
        print(name, bounds)


if __name__ == "__main__":
    main()
