
"""Memory-efficient PaySim feature generation.

Uses the team's existing feature implementation.
Processes Parquet batches sequentially while preserving recipient state.
"""

from __future__ import annotations

import gc
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from shared.features.batch import build_feature_table
from shared.features.core import (
    FEATURE_NAMES,
    FEATURE_SCHEMA_VERSION,
    PAYSIM_COLUMN_MAP,
    DictStore,
)



INPUT = ROOT / "data" / "cache" / "paysim.parquet"
OUTPUT = ROOT / "data" / "cache" / (
    f"features_v{FEATURE_SCHEMA_VERSION}_chunked.parquet"
)

BATCH_SIZE = 5_000

EXPECTED_ROWS = 6_362_620
EXPECTED_SCORED_ROWS = 2_770_409

def main():
    if not INPUT.is_file():
        raise FileNotFoundError(INPUT)

    parquet = pq.ParquetFile(INPUT)

    if parquet.metadata.num_rows != EXPECTED_ROWS:
        raise ValueError(
            f"Unexpected input row count: {parquet.metadata.num_rows}"
        )

    store = DictStore()
    hasher = hashlib.sha256()

    total_rows = 0
    total_features = 0
    previous_step = None

    writer = None
    temporary = OUTPUT.with_suffix(".tmp.parquet")

    schema = pa.schema(
        [("row_index", pa.int64())]
        + [(name, pa.float64()) for name in FEATURE_NAMES]
    )

    print("Feature schema:", FEATURE_SCHEMA_VERSION)
    print("Input rows:", EXPECTED_ROWS)
    print("Batch size:", BATCH_SIZE)
    print("Starting sequential processing...")

    try:
        for batch in parquet.iter_batches(
            batch_size=BATCH_SIZE,
            columns=list(PAYSIM_COLUMN_MAP),
        ):
            frame = batch.to_pandas()

            batch_rows = len(frame)

            if batch_rows == 0:
                continue

            first_step = int(frame["step"].iloc[0])

            if previous_step is not None and first_step < previous_step:
                raise ValueError("Input is not chronologically ordered")

            if not frame["step"].is_monotonic_increasing:
                raise ValueError("Batch is not chronologically ordered")

            previous_step = int(frame["step"].iloc[-1])

            start = total_rows
            frame.index = range(start, start + batch_rows)

            features, store = build_feature_table(
                frame,
                store=store,
                validate=True,
            )

            if not features.empty:
                indices = features.index.to_numpy(dtype="int64")
                values = features.to_numpy(dtype="float64")

                hasher.update(
                    np.ascontiguousarray(indices).tobytes()
                )
                hasher.update(
                    np.ascontiguousarray(values).tobytes()
                )

                arrays = [
                    pa.array(indices, type=pa.int64())
                ]

                for i in range(len(FEATURE_NAMES)):
                    arrays.append(
                        pa.array(values[:, i], type=pa.float64())
                    )

                table = pa.Table.from_arrays(
                    arrays,
                    schema=schema,
                )

                if writer is None:
                    writer = pq.ParquetWriter(
                        temporary,
                        schema,
                        compression="snappy",
                    )

                writer.write_table(table)
                total_features += len(features)

            total_rows += batch_rows

            if total_rows % 100_000 < BATCH_SIZE:
                print(
                    f"Processed {total_rows:,} / {EXPECTED_ROWS:,} "
                    f"| Features: {total_features:,} "
                    f"| State accounts: {len(store.data):,}"
                )

            del frame, features, batch
            gc.collect()

        if total_rows != EXPECTED_ROWS:
            raise ValueError(
                f"Processed {total_rows:,} rows; "
                f"expected {EXPECTED_ROWS:,}"
            )

        if total_features != EXPECTED_SCORED_ROWS:
            raise ValueError(
                f"Generated {total_features:,} features; "
                f"expected {EXPECTED_SCORED_ROWS:,}"
            )

        if writer is None:
            raise RuntimeError("No feature batches were generated")

        writer.close()
        writer = None

        temporary.replace(OUTPUT)

        print("\n===== FEATURE GENERATION COMPLETE =====")
        print("Schema:", FEATURE_SCHEMA_VERSION)
        print("Input rows:", total_rows)
        print("Feature rows:", total_features)
        print("State accounts:", len(store.data))
        print("Features SHA-256:", hasher.hexdigest())
        print("Output:", OUTPUT)
        print(
            "Output size (MB):",
            round(OUTPUT.stat().st_size / 1_000_000, 2),
        )

    except Exception:
        if writer is not None:
            writer.close()

        temporary.unlink(missing_ok=True)
        raise


if __name__ == "__main__":
    main()
