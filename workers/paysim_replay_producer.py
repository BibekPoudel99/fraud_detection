"""Publish PaySim TRANSFER and CASH_OUT events to Redis Streams."""

import asyncio
import csv
import logging
import os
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

SCORED_TYPES = {"TRANSFER", "CASH_OUT"}


def make_event(row: dict, row_index: int) -> dict:
    return {
        "transaction_id": f"paysim:{row_index}",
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

    redis = Redis.from_url(REDIS_URL, decode_responses=True)
    await redis.ping()

    published = 0
    scanned = 0
    pipeline = redis.pipeline(transaction=False)

    try:
        with CSV_PATH.open("r", newline="", encoding="utf-8") as file:
            reader = csv.DictReader(file)

            required = {
                "step", "type", "amount", "nameOrig",
                "oldbalanceOrg", "newbalanceOrig", "nameDest",
                "oldbalanceDest", "newbalanceDest",
            }
            missing = required - set(reader.fieldnames or [])
            if missing:
                raise ValueError(f"Missing CSV columns: {sorted(missing)}")

            for row_index, row in enumerate(reader):
                scanned += 1

                if row["type"] not in SCORED_TYPES:
                    continue

                pipeline.xadd(STREAM, make_event(row, row_index))
                published += 1

                if published % BATCH_SIZE == 0:
                    await pipeline.execute()
                    logger.info(
                        "Published %s events; scanned %s CSV rows",
                        published,
                        scanned,
                    )

                if MAX_EVENTS > 0 and published >= MAX_EVENTS:
                    break

            if published % BATCH_SIZE:
                await pipeline.execute()

        logger.info(
            "Replay producer finished: published=%s scanned=%s stream=%s",
            published,
            scanned,
            STREAM,
        )
    finally:
        await redis.aclose()


if __name__ == "__main__":
    asyncio.run(main())
