"""Flow A replay producer: publish PaySim replay-pool events to a Redis Stream.

Single producer, original row order (FEATURE_SPEC section 5, ordering rule 2). It emits EVERY row of
the replay file (D-20); the consumer skips unscored types. The replay file carries no label (D-21).

PAYSIM_MAX_EVENTS  stop after this many events (0 = all rows).
PAYSIM_RATE        events per second (0 = as fast as possible). event_ingested_at is stamped when the
                   event is published, so the decision latency (decision_written_at minus
                   event_ingested_at) is only meaningful when the rate is below what the consumer can
                   process. Unpaced, it measures the backlog in the stream, not the pipeline.
"""

import asyncio
import csv
import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from redis.asyncio import Redis

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
logger = logging.getLogger("paysim-producer")

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
STREAM = os.getenv("PAYSIM_STREAM", "fraud:paysim:transactions")
CSV_PATH = Path(os.getenv("PAYSIM_CSV_PATH", "/app/data/raw/paysim.csv"))
MAX_EVENTS = int(os.getenv("PAYSIM_MAX_EVENTS", "100"))
BATCH_SIZE = int(os.getenv("PAYSIM_BATCH_SIZE", "250"))
RATE = float(os.getenv("PAYSIM_RATE", "0"))

REQUIRED_COLUMNS = {
    "source_row_index",
    "step",
    "type",
    "amount",
    "nameOrig",
    "oldbalanceOrg",
    "newbalanceOrig",
    "nameDest",
    "oldbalanceDest",
    "newbalanceDest",
}


def make_event(row: dict) -> dict:
    return {
        "transaction_id": f"paysim:{int(row['source_row_index'])}",
        "step": str(int(row["step"])),
        "type": row["type"],
        "amount": str(float(row["amount"])),
        "name_orig": row["nameOrig"],
        "oldbalance_org": str(float(row["oldbalanceOrg"])),
        "newbalance_orig": str(float(row["newbalanceOrig"])),
        "name_dest": row["nameDest"],
        "oldbalance_dest": str(float(row["oldbalanceDest"])),
        "newbalance_dest": str(float(row["newbalanceDest"])),
        "event_ingested_at": datetime.now(timezone.utc).isoformat(),
    }


async def main() -> None:
    if not CSV_PATH.is_file():
        raise FileNotFoundError(f"PaySim CSV not found: {CSV_PATH}")
    if BATCH_SIZE < 1:
        raise ValueError("PAYSIM_BATCH_SIZE must be positive")
    if RATE < 0:
        raise ValueError("PAYSIM_RATE must not be negative")

    redis = Redis.from_url(REDIS_URL, decode_responses=True)
    await redis.ping()

    published = 0
    pipeline = redis.pipeline(transaction=False)
    interval = 1.0 / RATE if RATE > 0 else 0.0
    next_at = time.monotonic()

    try:
        with CSV_PATH.open("r", newline="", encoding="utf-8") as file:
            reader = csv.DictReader(file)
            missing = REQUIRED_COLUMNS - set(reader.fieldnames or [])
            if missing:
                raise ValueError(f"Missing CSV columns: {sorted(missing)}")

            for row in reader:
                if RATE > 0:
                    now = time.monotonic()
                    if now < next_at:
                        await asyncio.sleep(next_at - now)
                    next_at = max(next_at, now) + interval
                    await redis.xadd(STREAM, make_event(row))
                else:
                    pipeline.xadd(STREAM, make_event(row))
                published += 1

                if RATE > 0 and published % 500 == 0:
                    logger.info("Published %s events", published)
                elif RATE <= 0 and published % BATCH_SIZE == 0:
                    await pipeline.execute()
                    logger.info("Published %s events", published)

                if MAX_EVENTS > 0 and published >= MAX_EVENTS:
                    break

            if RATE <= 0 and published % BATCH_SIZE:
                await pipeline.execute()

        logger.info(
            "Replay producer finished: published=%s stream=%s rate=%s",
            published,
            STREAM,
            RATE or "unpaced",
        )
    finally:
        await redis.aclose()


if __name__ == "__main__":
    asyncio.run(main())