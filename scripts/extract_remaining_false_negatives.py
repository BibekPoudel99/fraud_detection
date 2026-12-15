from pathlib import Path
import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "data" / "cache" / "paysim.parquet"

TARGETS = [5509072, 5563714, 5996408, 5996410]

COLUMNS = [
    "step", "type", "amount", "nameOrig",
    "oldbalanceOrg", "newbalanceOrig", "nameDest",
    "oldbalanceDest", "newbalanceDest",
    "isFraud", "isFlaggedFraud",
]

parquet = pq.ParquetFile(SOURCE)
remaining = set(TARGETS)
records = {}
row_group_start = 0

for group_index in range(parquet.num_row_groups):
    group_rows = parquet.metadata.row_group(group_index).num_rows
    group_end = row_group_start + group_rows

    positions = sorted(
        p for p in remaining if row_group_start <= p < group_end
    )

    if positions:
        table = parquet.read_row_group(group_index, columns=COLUMNS)
        local_indices = [p - row_group_start for p in positions]
        selected = table.take(pa.array(local_indices))

        for position, record in zip(positions, selected.to_pylist()):
            records[position] = record
            remaining.remove(position)

    row_group_start = group_end

if remaining:
    raise RuntimeError(f"Missing records: {sorted(remaining)}")

for position in TARGETS:
    print("\n" + "=" * 70)
    print("ORIGINAL PAYSIM ROW:", position)
    print("=" * 70)

    for name, value in records[position].items():
        print(f"{name:22s}: {value}")
