from collections import defaultdict
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "data" / "cache" / "paysim.parquet"

# Original PaySim test partition: zero-based, end-exclusive.
TEST_START = 5406876
TEST_END = 6040750

COLUMNS = [
    "type",
    "amount",
    "oldbalanceOrg",
    "newbalanceOrig",
    "oldbalanceDest",
    "newbalanceDest",
    "isFraud",
    "isFlaggedFraud",
]

conditions = [
    "zero_amount",
    "origin_unchanged",
    "destination_unchanged",
    "both_balances_unchanged",
]

counts = defaultdict(lambda: {
    "rows": 0,
    "zero_amount": 0,
    "origin_unchanged": 0,
    "destination_unchanged": 0,
    "both_balances_unchanged": 0,
    "flagged_fraud": 0,
})

parquet = pq.ParquetFile(SOURCE)
row_group_start = 0

print("Scanning original PaySim test partition...")
print("Rows:", TEST_END - TEST_START)

for group_index in range(parquet.num_row_groups):
    group_rows = parquet.metadata.row_group(group_index).num_rows
    group_end = row_group_start + group_rows

    overlap_start = max(TEST_START, row_group_start)
    overlap_end = min(TEST_END, group_end)

    if overlap_start < overlap_end:
        table = parquet.read_row_group(group_index, columns=COLUMNS)

        local_start = overlap_start - row_group_start
        length = overlap_end - overlap_start
        df = table.slice(local_start, length).to_pandas()

        for tx_type in ("TRANSFER", "CASH_OUT"):
            typed = df[df["type"] == tx_type]

            for fraud_label in (0, 1):
                subset = typed[typed["isFraud"] == fraud_label]

                if subset.empty:
                    continue

                key = (tx_type, fraud_label)

                zero_amount = subset["amount"].to_numpy() == 0
                origin_unchanged = (
                    subset["oldbalanceOrg"].to_numpy()
                    == subset["newbalanceOrig"].to_numpy()
                )
                destination_unchanged = (
                    subset["oldbalanceDest"].to_numpy()
                    == subset["newbalanceDest"].to_numpy()
                )
                both_unchanged = origin_unchanged & destination_unchanged

                counts[key]["rows"] += len(subset)
                counts[key]["zero_amount"] += int(zero_amount.sum())
                counts[key]["origin_unchanged"] += int(origin_unchanged.sum())
                counts[key]["destination_unchanged"] += int(destination_unchanged.sum())
                counts[key]["both_balances_unchanged"] += int(both_unchanged.sum())
                counts[key]["flagged_fraud"] += int(
                    (subset["isFlaggedFraud"].to_numpy() == 1).sum()
                )

    row_group_start = group_end

print("\n===== TEST PARTITION PATTERN COUNTS =====")

for tx_type in ("TRANSFER", "CASH_OUT"):
    for fraud_label in (0, 1):
        key = (tx_type, fraud_label)
        result = counts[key]

        print("\n" + "=" * 55)
        print(f"Type: {tx_type} | isFraud: {fraud_label}")
        print("Total rows:", result["rows"])

        for condition in conditions:
            count = result[condition]
            percentage = (
                100.0 * count / result["rows"]
                if result["rows"] else 0.0
            )
            print(f"{condition:30s}: {count:8d} ({percentage:.4f}%)")

        print("isFlaggedFraud = 1:", result["flagged_fraud"])

print("\n===== SCAN COMPLETE =====")
