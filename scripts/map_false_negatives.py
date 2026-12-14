from pathlib import Path
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parent.parent
FEATURE_FILE = ROOT / "data" / "cache" / "features_v1.0.0_chunked.parquet"

TARGETS = [
    2428454,
    2428455,
    2619154,
    2619155,
    2619156,
    2619157,
]

parquet = pq.ParquetFile(FEATURE_FILE)

print("Feature rows:", parquet.metadata.num_rows)
print("Mapping array positions to original PaySim row positions")

row_group_start = 0
remaining = set(TARGETS)
mapped = {}

for group_index in range(parquet.num_row_groups):
    group_rows = parquet.metadata.row_group(group_index).num_rows
    group_end = row_group_start + group_rows

    needed = [
        position - row_group_start
        for position in remaining
        if row_group_start <= position < group_end
    ]

    if needed:
        table = parquet.read_row_group(group_index, columns=["row_index"])
        values = table.column("row_index").to_pylist()

        for position in remaining.copy():
            if row_group_start <= position < group_end:
                local_position = position - row_group_start
                mapped[position] = values[local_position]
                remaining.remove(position)

    row_group_start = group_end

for position in TARGETS:
    print(
        f"Array position {position} -> "
        f"PaySim original row position {mapped.get(position, 'NOT FOUND')}"
    )

if remaining:
    print("Unmapped positions:", sorted(remaining))
