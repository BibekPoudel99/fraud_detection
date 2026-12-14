
"""Attach PaySim fraud labels to the frozen feature table.

Uses row_index to preserve exact chronological alignment.
Reads features in batches and validates all four split counts.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq


ROOT = Path(__file__).resolve().parent.parent

SOURCE_PATH = ROOT / "data" / "cache" / "paysim.parquet"
FEATURE_PATH = ROOT / "data" / "cache" / "features_v1.0.0_chunked.parquet"
SPLIT_PATH = ROOT / "docs" / "split_boundaries.json"

OUTPUT_PATH = ROOT / "data" / "cache" / "training_dataset_v1.0.0.parquet"
TEMP_PATH = OUTPUT_PATH.with_suffix(".tmp.parquet")

BATCH_SIZE = 5_000
SCORED_TYPES = ["TRANSFER", "CASH_OUT"]


def main() -> None:
    for path in (SOURCE_PATH, FEATURE_PATH, SPLIT_PATH):
        if not path.exists():
            raise FileNotFoundError(f"Required file not found: {path}")

    print("Loading original labels and transaction types...")

    source = pq.read_table(
        SOURCE_PATH,
        columns=["type", "isFraud"],
    )

    type_column = source.column("type")
    label_column = source.column("isFraud")

    scored_mask = pc.is_in(
        type_column,
        value_set=pa.array(SCORED_TYPES),
    )

    # Original row positions for TRANSFER and CASH_OUT transactions.
    scored_indices = pc.indices_nonzero(scored_mask)
    scored_labels = pc.cast(
        pc.filter(label_column, scored_mask),
        pa.int8(),
    )

    expected_rows = len(scored_indices)
    expected_fraud = int(pc.sum(scored_labels).as_py())

    print("Expected scored rows:", expected_rows)
    print("Expected fraud labels:", expected_fraud)

    del source, type_column, label_column, scored_mask

    feature_file = pq.ParquetFile(FEATURE_PATH)

    if feature_file.metadata.num_rows != expected_rows:
        raise ValueError(
            "Feature count does not match the number of scored transactions."
        )

    feature_names = [
        name for name in feature_file.schema_arrow.names
        if name != "row_index"
    ]

    output_schema = pa.schema(
        [
            pa.field(name, feature_file.schema_arrow.field(name).type)
            for name in feature_names
        ] + [pa.field("isFraud", pa.int8())]
    )

    split_config = json.loads(SPLIT_PATH.read_text(encoding="utf-8"))
    splits = split_config["splits"]

    split_counts = {
        name: {"rows": 0, "fraud": 0}
        for name in splits
    }

    feature_offset = 0
    total_fraud = 0
    writer = None

    try:
        writer = pq.ParquetWriter(
            TEMP_PATH,
            output_schema,
            compression="zstd",
        )

        print("Matching feature rows to original labels...")

        for batch_number, batch in enumerate(
            feature_file.iter_batches(batch_size=BATCH_SIZE),
            start=1,
        ):
            row_indices = batch.column(
                batch.schema.get_field_index("row_index")
            )

            batch_rows = batch.num_rows

            expected_index_batch = scored_indices.slice(
                feature_offset,
                batch_rows,
            )

            if len(expected_index_batch) != batch_rows:
                raise ValueError("Not enough original scored row indices.")

            actual_indices = row_indices.to_numpy(zero_copy_only=False)
            expected_indices = expected_index_batch.to_numpy(
                zero_copy_only=False
            )

            if not np.array_equal(actual_indices, expected_indices):
                raise ValueError(
                    f"Row-index mismatch in feature batch {batch_number}."
                )

            labels = scored_labels.slice(feature_offset, batch_rows)
            label_values = labels.to_numpy(zero_copy_only=False)

            total_fraud += int(label_values.sum())

            # Count rows and fraud labels within each chronological split.
            for split_name, bounds in splits.items():
                start = bounds["row_start"]
                end = bounds["row_end_exclusive"]

                mask = (actual_indices >= start) & (actual_indices < end)

                split_counts[split_name]["rows"] += int(mask.sum())
                split_counts[split_name]["fraud"] += int(
                    label_values[mask].sum()
                )

            # Keep the features, discard row_index, and append the label.
            output_arrays = [
                batch.column(batch.schema.get_field_index(name))
                for name in feature_names
            ]
            output_arrays.append(labels)

            output_table = pa.Table.from_arrays(
                output_arrays,
                schema=output_schema,
            )

            writer.write_table(output_table)

            feature_offset += batch_rows

            if batch_number % 100 == 0:
                print(
                    f"Processed {feature_offset:,} / {expected_rows:,} rows"
                )

        if feature_offset != expected_rows:
            raise ValueError(
                f"Processed {feature_offset:,} rows; "
                f"expected {expected_rows:,}."
            )

        if total_fraud != expected_fraud:
            raise ValueError("Total fraud-label count does not match.")

        print("\nChecking chronological split counts...")

        for split_name, bounds in splits.items():
            actual = split_counts[split_name]

            if actual["rows"] != bounds["scoped_rows"]:
                raise ValueError(
                    f"{split_name}: row count mismatch. "
                    f"Expected {bounds['scoped_rows']:,}, "
                    f"got {actual['rows']:,}."
                )

            if actual["fraud"] != bounds["fraud"]:
                raise ValueError(
                    f"{split_name}: fraud count mismatch. "
                    f"Expected {bounds['fraud']:,}, "
                    f"got {actual['fraud']:,}."
                )

            print(
                f"{split_name}: {actual['rows']:,} rows, "
                f"{actual['fraud']:,} fraud — PASS"
            )

    finally:
        if writer is not None:
            writer.close()

    os.replace(TEMP_PATH, OUTPUT_PATH)

    print("\n===== TRAINING DATA PREPARATION COMPLETE =====")
    print("Output:", OUTPUT_PATH)
    print("Rows:", feature_offset)
    print("Feature columns:", len(feature_names))
    print("Fraud labels:", total_fraud)
    print("File size (MB):", round(OUTPUT_PATH.stat().st_size / 1_000_000, 2))


if __name__ == "__main__":
    main()
