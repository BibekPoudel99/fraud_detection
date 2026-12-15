"""Analyze NEPSE floorsheet events using rolling statistical rules.

This is an independent market-activity anomaly detector.
It does not use the PaySim fraud model or shared PaySim features.
"""

import asyncio
import json
import logging
import math
import os
import statistics
from datetime import date, datetime
from typing import Any

import httpx

from redis.asyncio import Redis
from redis.exceptions import ResponseError


logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("nepse-anomaly-consumer")

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
CORE_API_URL = os.getenv("CORE_API_URL", "http://core-api:8000")
INTERNAL_API_TOKEN = os.getenv("INTERNAL_API_TOKEN", "")

INPUT_STREAM = os.getenv("NEPSE_STREAM", "transactions.nepse")
OUTPUT_STREAM = os.getenv(
    "NEPSE_ANALYSIS_STREAM",
    "transactions.nepse.analysis",
)
DLQ_STREAM = os.getenv(
    "NEPSE_DLQ_STREAM",
    "transactions.nepse.failed",
)

GROUP_NAME = os.getenv("NEPSE_CONSUMER_GROUP", "nepse-anomaly-v1")
CONSUMER_NAME = os.getenv("NEPSE_CONSUMER_NAME", "nepse-consumer-1")

WINDOW_SIZE = int(os.getenv("NEPSE_WINDOW_SIZE", "20"))
MIN_BASELINE = int(os.getenv("NEPSE_MIN_BASELINE", "4"))
ZSCORE_THRESHOLD = float(os.getenv("NEPSE_ZSCORE_THRESHOLD", "3.0"))

PROCESSED_TTL = 7 * 24 * 60 * 60

MAX_RETRIES = int(os.getenv("NEPSE_MAX_RETRIES", "3"))
RETRY_HASH = "nepse:consumer:retries"
PENDING_MIN_IDLE_MS = int(os.getenv("NEPSE_PENDING_MIN_IDLE_MS", "60000"))
XAUTOCLAIM_COUNT = 1

METRICS = ("quantity", "amount", "rate")


def calculate_zscore(
    current_value: float,
    previous_values: list[float],
) -> float | None:
    """Calculate a z-score using previous observations only."""
    if len(previous_values) < MIN_BASELINE:
        return None

    mean = statistics.mean(previous_values)
    deviation = statistics.pstdev(previous_values)

    if deviation == 0:
        return None

    return (current_value - mean) / deviation


def validate_event(fields: dict[str, str]) -> dict[str, Any]:
    """Validate and normalize a complete NEPSE Redis event."""
    required = {
        "event_id",
        "data_source",
        "symbol",
        "contract_id",
        "buyer_broker",
        "seller_broker",
        "quantity",
        "amount",
        "rate",
        "business_date",
        "timestamp",
        "payload",
    }

    missing = required - fields.keys()
    if missing:
        raise ValueError(f"Missing event fields: {sorted(missing)}")

    if fields["data_source"] not in {"synthetic_demo", "nepse_live"}:
        raise ValueError("Unsupported NEPSE data source.")

    symbol = fields["symbol"].strip().upper()
    contract_id = fields["contract_id"].strip()

    if not symbol:
        raise ValueError("Symbol cannot be empty.")
    if not contract_id:
        raise ValueError("Contract ID cannot be empty.")

    buyer_broker = int(fields["buyer_broker"])
    seller_broker = int(fields["seller_broker"])
    quantity = float(fields["quantity"])
    amount = float(fields["amount"])
    rate = float(fields["rate"])

    if buyer_broker <= 0 or seller_broker <= 0:
        raise ValueError("Broker IDs must be positive integers.")

    for name, value in {
        "quantity": quantity,
        "amount": amount,
        "rate": rate,
    }.items():
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"Invalid {name}: {value}")

    if not quantity.is_integer():
        raise ValueError("Quantity must be a whole number.")

    business_date = date.fromisoformat(fields["business_date"])
    timestamp = datetime.fromisoformat(
        fields["timestamp"].replace("Z", "+00:00")
    )

    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError("Event timestamp must include a timezone.")

    raw_payload = json.loads(fields["payload"])
    if not isinstance(raw_payload, dict):
        raise ValueError("Original payload must be a JSON object.")

    return {
        "event_id": fields["event_id"],
        "data_source": fields["data_source"],
        "contract_id": contract_id,
        "symbol": symbol,
        "buyer_broker": buyer_broker,
        "seller_broker": seller_broker,
        "quantity": quantity,
        "amount": amount,
        "rate": rate,
        "business_date": business_date.isoformat(),
        "timestamp": timestamp.isoformat(),
        "raw_payload": raw_payload,
    }


async def load_baseline(
    redis: Redis,
    symbol: str,
) -> dict[str, list[float]]:
    """Read previously observed values for one symbol."""
    result = {}

    for metric in METRICS:
        key = f"nepse:baseline:{symbol}:{metric}"
        values = await redis.lrange(key, 0, -1)
        result[metric] = [float(value) for value in values]

    return result


async def analyze_event(
    redis: Redis,
    event: dict[str, Any],
) -> dict[str, Any]:
    """Score an event before adding it to the rolling baseline."""
    symbol = event["symbol"]
    baseline = await load_baseline(redis, symbol)

    scores = {}
    reasons = []

    for metric in METRICS:
        score = calculate_zscore(
            event[metric],
            baseline[metric],
        )

        scores[metric] = score

        if score is not None and abs(score) >= ZSCORE_THRESHOLD:
            reasons.append(
                f"{metric}_zscore_threshold_exceeded"
            )

    return {
        "event_id": event["event_id"],
        "data_source": event["data_source"],
        "symbol": symbol,
        "contract_id": event["contract_id"],
        "timestamp": event["timestamp"],
        "quantity": event["quantity"],
        "amount": event["amount"],
        "rate": event["rate"],
        "is_anomaly": bool(reasons),
        "anomaly_reasons": reasons,
        "z_scores": scores,
        "baseline_count": {
            metric: len(baseline[metric])
            for metric in METRICS
        },
        "detection_method": "rolling_zscore_and_rules",
    }


async def load_saved_analysis(
    redis: Redis,
    event_id: str,
) -> dict[str, Any]:
    """Retrieve the original analysis for an already processed event."""
    rows = await redis.xrevrange(
        OUTPUT_STREAM,
        max="+",
        min="-",
        count=10000,
    )

    for _, fields in rows:
        if fields.get("event_id") != event_id:
            continue

        try:
            analysis = json.loads(fields["analysis"])
        except (KeyError, json.JSONDecodeError) as exc:
            raise RuntimeError(
                f"Stored analysis is invalid for {event_id}"
            ) from exc

        if not isinstance(analysis, dict):
            raise RuntimeError(
                f"Stored analysis is not an object for {event_id}"
            )

        if analysis.get("event_id") != event_id:
            raise RuntimeError(
                f"Stored analysis ID mismatch for {event_id}"
            )

        return analysis

    raise RuntimeError(
        f"No saved analysis found for processed event {event_id}"
    )


async def persist_analysis(
    redis: Redis,
    event: dict[str, Any],
    analysis: dict[str, Any],
) -> None:
    """Atomically save the result, update baselines and mark processed."""
    event_id = event["event_id"]
    symbol = event["symbol"]

    processed_key = f"nepse:processed:{event_id}"

    if await redis.exists(processed_key):
        logger.info("Skipping duplicate event: %s", event_id)
        return

    pipeline = redis.pipeline(transaction=True)

    pipeline.set(
        processed_key,
        "1",
        ex=PROCESSED_TTL,
    )

    for metric in METRICS:
        key = f"nepse:baseline:{symbol}:{metric}"

        pipeline.rpush(key, str(event[metric]))
        pipeline.ltrim(key, -WINDOW_SIZE, -1)

    pipeline.xadd(
        OUTPUT_STREAM,
        {
            "event_id": event_id,
            "data_source": event["data_source"],
            "symbol": symbol,
            "is_anomaly": str(analysis["is_anomaly"]).lower(),
            "analysis": json.dumps(analysis),
        },
        maxlen=10000,
        approximate=True,
    )

    await pipeline.execute()


async def process_message(
    redis: Redis,
    stream_id: str,
    fields: dict[str, str],
) -> None:
    """Persist to Core API before updating Redis or acknowledging."""
    try:
        event = validate_event(fields)

        processed_key = f"nepse:processed:{event['event_id']}"
        already_processed = bool(await redis.exists(processed_key))

        if already_processed:
            # Reuse the original assessment; never recalculate a duplicate.
            analysis = await load_saved_analysis(
                redis,
                event["event_id"],
            )
            logger.info(
                "Reconciling processed event with Core API: %s",
                event["event_id"],
            )
        else:
            analysis = await analyze_event(redis, event)

        request_body = {
            "event": event,
            "analysis": analysis,
        }

        headers = {
            "X-Internal-Token": INTERNAL_API_TOKEN,
        }

        # Core API persistence is required even when the Redis marker exists.
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.post(
                f"{CORE_API_URL.rstrip('/')}/internal/nepse/analysis",
                json=request_body,
                headers=headers,
            )
            response.raise_for_status()

        # Only new events update the rolling baseline and output stream.
        # Existing events already have these Redis records.
        if not already_processed:
            await persist_analysis(redis, event, analysis)

        # Acknowledge only after Core API persistence succeeds.
        await redis.xack(INPUT_STREAM, GROUP_NAME, stream_id)

        if analysis["is_anomaly"]:
            logger.warning(
                "ANOMALY symbol=%s event=%s reasons=%s scores=%s",
                event["symbol"],
                event["event_id"],
                analysis["anomaly_reasons"],
                analysis["z_scores"],
            )
        else:
            logger.info(
                "Normal market event symbol=%s event=%s",
                event["symbol"],
                event["event_id"],
            )

    except (ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
        logger.error(
            "Invalid NEPSE event stream_id=%s error=%s",
            stream_id,
            exc,
        )

        await redis.xadd(
            DLQ_STREAM,
            {
                "source_stream": INPUT_STREAM,
                "source_stream_id": stream_id,
                "error": str(exc),
                "original_fields": json.dumps(fields),
            },
            maxlen=1000,
            approximate=True,
        )

        await redis.xack(INPUT_STREAM, GROUP_NAME, stream_id)


async def handle_message(
    redis: Redis,
    stream_id: str,
    fields: dict[str, str],
) -> None:
    """Process one NEPSE message with bounded retries and DLQ handling."""
    try:
        await process_message(redis, stream_id, fields)

    except Exception as exc:
        attempts = await redis.hincrby(
            RETRY_HASH,
            stream_id,
            1,
        )

        logger.exception(
            "NEPSE message processing failed "
            "stream_id=%s attempt=%s/%s",
            stream_id,
            attempts,
            MAX_RETRIES,
        )

        if attempts >= MAX_RETRIES:
            await redis.xadd(
                DLQ_STREAM,
                {
                    "source_stream": INPUT_STREAM,
                    "source_stream_id": stream_id,
                    "error": str(exc),
                    "attempts": str(attempts),
                    "original_fields": json.dumps(fields),
                },
                maxlen=1000,
                approximate=True,
            )

            await redis.xack(
                INPUT_STREAM,
                GROUP_NAME,
                stream_id,
            )

            # Cleanup must not retry an already acknowledged DLQ message.
            try:
                await redis.hdel(RETRY_HASH, stream_id)
            except Exception:
                logger.exception(
                    "Could not clear DLQ retry counter for stream_id=%s",
                    stream_id,
                )

            logger.error(
                "NEPSE message moved to DLQ stream_id=%s attempts=%s",
                stream_id,
                attempts,
            )

        else:
            delay = min(2 ** (attempts - 1), 5)
            logger.warning(
                "Retrying NEPSE message in %s seconds stream_id=%s",
                delay,
                stream_id,
            )
            await asyncio.sleep(delay)

    else:
        # process_message owns acknowledgement after persistence.
        # Retry-counter cleanup is best-effort only.
        try:
            await redis.hdel(RETRY_HASH, stream_id)
        except Exception:
            logger.exception(
                "Could not clear retry counter for stream_id=%s",
                stream_id,
            )

async def claim_stale_messages(
    redis: Redis,
    cursor: str = "0-0",
) -> tuple[str, list[tuple[str, dict[str, str]]]]:
    """Claim one sufficiently idle pending message from any old consumer."""
    response = await redis.xautoclaim(
        INPUT_STREAM,
        GROUP_NAME,
        CONSUMER_NAME,
        PENDING_MIN_IDLE_MS,
        start_id=cursor,
        count=XAUTOCLAIM_COUNT,
    )

    next_cursor = str(response[0])
    messages = response[1]
    deleted_ids = response[2] if len(response) > 2 else []

    if deleted_ids:
        try:
            await redis.hdel(RETRY_HASH, *deleted_ids)
        except Exception:
            logger.warning(
                "Could not clean retry counters for deleted stream entries: %s",
                deleted_ids,
                exc_info=True,
            )

    return next_cursor, messages


async def ensure_consumer_group(redis: Redis) -> None:
    """Create the consumer group if it does not exist."""
    try:
        await redis.xgroup_create(
            INPUT_STREAM,
            GROUP_NAME,
            id="0",
            mkstream=True,
        )
        logger.info("Created Redis consumer group: %s", GROUP_NAME)

    except ResponseError as exc:
        if "BUSYGROUP" not in str(exc):
            raise

        logger.info("Redis consumer group already exists: %s", GROUP_NAME)


async def main() -> None:
    if not INTERNAL_API_TOKEN:
        raise RuntimeError("INTERNAL_API_TOKEN is required.")

    if WINDOW_SIZE < MIN_BASELINE or MIN_BASELINE < 2:
        raise ValueError("Invalid rolling window or minimum baseline.")

    if MAX_RETRIES < 1:
        raise ValueError("NEPSE_MAX_RETRIES must be at least 1.")

    redis = Redis.from_url(
    REDIS_URL,
    decode_responses=True,
    socket_timeout=15,
    socket_connect_timeout=5,
)

    try:
        await redis.ping()
        await ensure_consumer_group(redis)

        logger.info(
            "NEPSE consumer started input=%s output=%s consumer=%s",
            INPUT_STREAM,
            OUTPUT_STREAM,
            CONSUMER_NAME,
        )

        claim_cursor = "0-0"

        while True:
            # Recover stale messages, including those owned by old consumer identities.
            claim_cursor, claimed_messages = await claim_stale_messages(
                redis,
                claim_cursor,
            )

            if claimed_messages:
                logger.info(
                    "Claimed %s stale NEPSE message(s) for recovery",
                    len(claimed_messages),
                )
                for stream_id, fields in claimed_messages:
                    logger.info("Processing reclaimed stream_id=%s", stream_id)
                    await handle_message(redis, stream_id, fields)

                # Give reclaimed messages their own processing pass. If processing
                # fails, the normal pending-read path handles their retry later.
                continue

            logger.info("Checking pending messages for consumer=%s", CONSUMER_NAME)

            messages = await redis.xreadgroup(
                GROUP_NAME,
                CONSUMER_NAME,
                {INPUT_STREAM: "0"},
                count=10,
            )

            pending_count = sum(len(entries) for _, entries in (messages or []))
            logger.info("Pending read returned %s messages", pending_count)

            if pending_count == 0:
                logger.info("No pending messages; waiting for new events")

                messages = await redis.xreadgroup(
                    GROUP_NAME,
                    CONSUMER_NAME,
                    {INPUT_STREAM: ">"},
                    count=10,
                    block=5000,
                )

                new_count = sum(len(entries) for _, entries in (messages or []))
                logger.info("New-message read returned %s messages", new_count)

            for stream_name, entries in messages or []:
                for stream_id, fields in entries:
                    logger.info("Processing stream_id=%s", stream_id)
                    await handle_message(redis, stream_id, fields)
    finally:
        await redis.aclose()


if __name__ == "__main__":
    asyncio.run(main())
