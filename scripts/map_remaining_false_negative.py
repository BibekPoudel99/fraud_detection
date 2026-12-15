from pathlib import Path
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parent.parent
FEATURE_FILE = ROOT / "data" / "cache" / "features_v1.0.0_chunked.parquet"

TARGET = 2409794
parquet = pq.ParquetFile(FEATURE_FILE)

row_group_start = 0
original_position = None

for group_index in range(parquet.num_row_groups):
    group_rows = parquet.metadata.row_group(group_index).num_rows
    group_end = row_group_start + group_rows

    if row_group_start <= TARGET < group_end:
        table = parquet.read_row_group(group_index, columns=["row_index"])
        original_position = table.column("row_index")[TARGET - row_group_start].as_py()
        break

    row_group_start = group_end

if original_position is None:
    raise RuntimeError("Target position was not found")

print("Training-array position:", TARGET)
print("Original PaySim row position:", original_position)
