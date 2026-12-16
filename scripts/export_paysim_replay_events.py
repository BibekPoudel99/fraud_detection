from pathlib import Path

import pandas as pd

SOURCE = Path("data/raw/paysim.csv")
OUTPUT = Path("data/replay/paysim_replay_events.csv")
TEMP_OUTPUT = OUTPUT.with_suffix(".csv.tmp")

ROW_START = 6_040_750
ROW_END = 6_362_620  # exclusive
CHUNK_SIZE = 100_000

PAYLOAD_COLUMNS = [
    "step",
    "type",
    "amount",
    "nameOrig",
    "oldbalanceOrg",
    "newbalanceOrig",
    "nameDest",
    "oldbalanceDest",
    "newbalanceDest",
]
OUTPUT_COLUMNS = ["source_row_index", *PAYLOAD_COLUMNS]


def main() -> None:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"PaySim source not found: {SOURCE}")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    TEMP_OUTPUT.unlink(missing_ok=True)

    position = 0
    written = 0
    first_chunk = True

    for chunk in pd.read_csv(
        SOURCE,
        usecols=PAYLOAD_COLUMNS,
        chunksize=CHUNK_SIZE,
    ):
        chunk_end = position + len(chunk)
        start = max(position, ROW_START)
        end = min(chunk_end, ROW_END)

        if start < end:
            selected = chunk.iloc[start - position : end - position].copy()
            selected.insert(0, "source_row_index", range(start, end))
            selected = selected[OUTPUT_COLUMNS]
            selected.to_csv(
                TEMP_OUTPUT,
                mode="w" if first_chunk else "a",
                header=first_chunk,
                index=False,
            )
            first_chunk = False
            written += len(selected)

        position = chunk_end
        if position >= ROW_END:
            break

    expected = ROW_END - ROW_START
    if written != expected:
        TEMP_OUTPUT.unlink(missing_ok=True)
        raise RuntimeError(f"Expected {expected} replay rows; wrote {written}")

    TEMP_OUTPUT.replace(OUTPUT)
    print(f"Wrote {written} label-free replay rows to {OUTPUT}")


if __name__ == "__main__":
    main()