from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "data" / "cache" / "paysim.parquet"

TARGETS = [
    5563713,
    5563714,
    5996407,
    5996408,
    5996409,
    5996410,
]

COLUMNS = [
    "step",
    "type",
    "amount",
    "nameOrig",
    "oldbalanceOrg",
    "newbalanceOrig",
    "nameDest",
    "oldbalanceDest",
    "newbalanceDest",
    "isFraud",
    "isFlaggedFraud",
]

parquet = pq.ParquetFile(SOURCE)

available = set(parquet.schema_arrow.names)
missing = set(COLUMNS) - available

if missing:
    raise ValueError(f"Missing columns in source dataset: {sorted(missing)}")

print("Source rows:", parquet.metadata.num_rows)
print("Extracting original zero-based row positions:", TARGETS)

remaining = set(TARGETS)
records = {}
row_group_start = 0

for group_index in range(parquet.num_row_groups):
    group_rows = parquet.metadata.row_group(group_index).num_rows
    group_end = row_group_start + group_rows

    positions = sorted(
        position for position in remaining
        if row_group_start <= position < group_end
    )

    if positions:
        table = parquet.read_row_group(
            group_index,
            columns=COLUMNS,
        )

        local_indices = [position - row_group_start for position in positions]
        selected = table.take(pa.array(local_indices))

        for position, record in zip(positions, selected.to_pylist()):
            records[position] = record
            remaining.remove(position)

    row_group_start = group_end

if remaining:
    raise RuntimeError(f"Could not locate original rows: {sorted(remaining)}")

for position in TARGETS:
    print("\n" + "=" * 75)
    print(f"ORIGINAL PAYSIM ROW: {position}")
    print("=" * 75)

    for name, value in records[position].items():
        print(f"{name:22s}: {value}")

print("\n===== FRAUD LABEL SUMMARY =====")
for position in TARGETS:
    record = records[position]
    print(
        f"Row {position}: "
        f"type={record['type']}, "
        f"isFraud={record['isFraud']}, "
        f"isFlaggedFraud={record['isFlaggedFraud']}"
    )
