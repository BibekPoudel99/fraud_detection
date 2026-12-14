"""Publish NEPSE floorsheet fixture events to a dedicated Redis Stream.

The fixture mode is for local pipeline testing only. It does not represent
live NEPSE market data.
"""

import asyncio
import json
import logging
import os
from pathlib import Path
from typing import Any

from redis.asyncio import Redis


logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("nepse-ingestion-producer")

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
NEPSE_STREAM = os.getenv("NEPSE_STREAM", "transactions.nepse")
FIXTURE_PATH = Path(
    os.getenv(
        "NEPSE_FIXTURE_PATH",
        "/app/workers/fixtures/nepse_floorsheet_sample.json",
    )
)

REQUIRED_FIELDS = {
    "contract_id",
    "symbol",
    "buyer_broker",
    "seller_broker",
    "quantity",
    "rate",
    "amount",
    "business_date",
    "timestamp",
}


def load_fixture(path: Path) -> list[dict[str, Any]]:
    """Load and validate the illustrative floorsheet fixture."""
    if not path.is_file():
        raise FileNotFoundError(f"NEPSE fixture not found: {path}")

    with path.open("r", encoding="utf-8-sig") as file:
        document = json.load(file)

    if document.get("dataset_type") != "synthetic_demo":
        raise ValueError("Only synthetic_demo fixture data is accepted.")

    events = document.get("events")

    if not isinstance(events, list) or not events:
        raise ValueError("Fixture must contain a non-empty events list.")

    validated = []
    seen_ids = set()

    for index, event in enumerate(events):
        if not isinstance(event, dict):
            raise ValueError(f"Event {index} must be a JSON object.")

        missing = REQUIRED_FIELDS - event.keys()
        if missing:
            raise ValueError(
                f"Event {index} is missing fields: {sorted(missing)}"
            )

        contract_id = str(event["contract_id"]).strip()
        symbol = str(event["symbol"]).strip().upper()

        if not contract_id or not symbol:
            raise ValueError(f"Event {index} has an empty ID or symbol.")

        if contract_id in seen_ids:
            raise ValueError(f"Duplicate contract_id: {contract_id}")

        seen_ids.add(contract_id)

        try:
            buyer_broker = int(event["buyer_broker"])
            seller_broker = int(event["seller_broker"])
            quantity = int(event["quantity"])
            rate = float(event["rate"])
            amount = float(event["amount"])
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"Event {contract_id} contains invalid numeric values."
            ) from exc

        if min(buyer_broker, seller_broker, quantity) <= 0:
            raise ValueError(f"Event {contract_id} has non-positive IDs or quantity.")

        if not all(map(lambda value: value > 0 and value < float("inf"),
                       (rate, amount))):
            raise ValueError(f"Event {contract_id} has invalid rate or amount.")

        validated.append(
            {
                **event,
                "contract_id": contract_id,
                "symbol": symbol,
                "buyer_broker": buyer_broker,
                "seller_broker": seller_broker,
                "quantity": quantity,
                "rate": rate,
                "amount": amount,
            }
        )

    return validated


async def publish_events(
    redis: Redis,
    events: list[dict[str, Any]],
) -> int:
    """Publish fixture records to the dedicated NEPSE stream."""
    published = 0

    for event in events:
        event_id = f"nepse:synthetic_demo:{event['contract_id']}"

        fields = {
            "event_id": event_id,
            "data_source": "synthetic_demo",
            "symbol": event["symbol"],
            "contract_id": event["contract_id"],
            "buyer_broker": str(event["buyer_broker"]),
            "seller_broker": str(event["seller_broker"]),
            "quantity": str(event["quantity"]),
            "rate": str(event["rate"]),
            "amount": str(event["amount"]),
            "business_date": event["business_date"],
            "timestamp": event["timestamp"],
            "payload": json.dumps(event, separators=(",", ":")),
        }

        stream_id = await redis.xadd(NEPSE_STREAM, fields)

        logger.info(
            "Published event_id=%s stream_id=%s symbol=%s quantity=%s",
            event_id,
            stream_id,
            event["symbol"],
            event["quantity"],
        )
        published += 1

    return published


async def main() -> None:
    events = load_fixture(FIXTURE_PATH)

    logger.info(
        "Loaded %s synthetic NEPSE fixture events from %s",
        len(events),
        FIXTURE_PATH,
    )

    redis = Redis.from_url(REDIS_URL, decode_responses=True)

    try:
        await redis.ping()
        published = await publish_events(redis, events)

        logger.info(
            "Fixture publishing completed: %s events published to %s",
            published,
            NEPSE_STREAM,
        )
    finally:
        await redis.aclose()


if __name__ == "__main__":
    asyncio.run(main())
