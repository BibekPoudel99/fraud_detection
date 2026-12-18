"""Consume PaySim events and persist fraud predictions."""

import asyncio
import json
import logging
import os
from datetime import datetime
from typing import Any

from redis.asyncio import Redis
import httpx
from redis.exceptions import ResponseError

from shared.features import (
    AccountState,
    TransactionEvent,
    compute_features,
    update_dest_state,
)
from shared.features.core import FEATURE_SCHEMA_VERSION, SCORED_TYPES
from shared.features.redis_store import (  # one definition of key + JSON format, shared with the priming ETL
    PROCESSED_PREFIX,
    STATE_PREFIX,
    account_key,
    load_account_state,
    processed_key,
    serialize_account_state,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
logger = logging.getLogger("paysim-consumer")

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
STREAM = os.getenv("PAYSIM_STREAM", "fraud:paysim:transactions")
GROUP = os.getenv("PAYSIM_GROUP", "paysim-fraud-v1")
CONSUMER = "paysim-consumer-1"

INFERENCE_URL = os.getenv(
    "INFERENCE_SERVICE_URL", "http://inference-service:8001"
).rstrip("/")
CORE_API_URL = os.getenv(
    "CORE_API_URL", "http://core-api:8000"
).rstrip("/")
INTERNAL_API_TOKEN = os.environ["INTERNAL_API_TOKEN"]

MAX_RETRIES = 3
NON_RETRYABLE_STATUS_CODES = frozenset({400, 401, 403, 404, 409, 422})
PENDING_MIN_IDLE_MS = 60_000
XAUTOCLAIM_COUNT = 1
RETRY_HASH = "fraud:paysim:retries"
DLQ_STREAM = "fraud:paysim:failed"

STATE_UPDATE_SCRIPT = """
if redis.call('EXISTS', KEYS[2]) == 1 then
    return 0
end
redis.call('SET', KEYS[1], ARGV[1])
redis.call('SET', KEYS[2], '1')
return 1
"""

def event_from_fields(fields: dict[str, str]) -> TransactionEvent:
    return TransactionEvent(
        step=int(fields["step"]),
        type=fields["type"],
        amount=float(fields["amount"]),
        name_orig=fields["name_orig"],
        oldbalance_org=float(fields["oldbalance_org"]),
        newbalance_orig=float(fields["newbalance_orig"]),
        name_dest=fields["name_dest"],
        oldbalance_dest=float(fields["oldbalance_dest"]),
        newbalance_dest=float(fields["newbalance_dest"]),
    )


async def advance_state_without_scoring(redis: Redis, fields: dict[str, str]) -> None:
    """Dead-letter path: apply the recipient-state update that scoring would have made.

    FEATURE_SPEC section 5, step 5: state advances on the dead-letter path too, otherwise one
    permanently failed TRANSFER leaves its recipient's later features wrong. It uses the same
    marker script as the normal path, so running it twice for one transaction_id changes state once.
    """
    try:
        event = event_from_fields(fields)
    except Exception:
        # A malformed event cannot be applied to state.
        logger.exception("Dead-lettered event is unparseable; state not advanced")
        return
    if event.type != "TRANSFER":
        return  # only a TRANSFER changes recipient state
    state_key = account_key(event.name_dest)
    dest_state = load_account_state(await redis.get(state_key))
    new_state = update_dest_state(event, dest_state)
    await redis.eval(
        STATE_UPDATE_SCRIPT,
        2,
        state_key,
        processed_key(fields["transaction_id"]),
        serialize_account_state(new_state),
    )

async def process_message(
    redis: Redis,
    http: httpx.AsyncClient,
    message_id: str,
    fields: dict[str, str],
) -> None:
    transaction_id = fields["transaction_id"]
    event = event_from_fields(fields)

    if event.type not in SCORED_TYPES:
        return

    state_key = account_key(event.name_dest)
    marker_key = processed_key(transaction_id)

    # A TRANSFER whose state was already committed must not be applied twice.
    if event.type == "TRANSFER" and await redis.exists(marker_key):
        logger.info("State already committed for %s", transaction_id)
        return

    raw_state = await redis.get(state_key)
    dest_state = load_account_state(raw_state)

    # Compute features using recipient state BEFORE this event.
    features = compute_features(event, dest_state)

    inference_response = await http.post(
        f"{INFERENCE_URL}/predict",
        headers={"X-Internal-Token": INTERNAL_API_TOKEN},
        json={
            "feature_schema_version": FEATURE_SCHEMA_VERSION,
            "instances": [{
                "transaction_id": transaction_id,
                "features": features,
            }],
        },
    )
    inference_response.raise_for_status()
    result = inference_response.json()

    predictions = result["predictions"]
    if len(predictions) != 1:
        raise ValueError("Inference service did not return exactly one prediction")

    prediction = predictions[0]
    thresholds = result["thresholds"]

    core_payload = {
        "transaction": {
            "transaction_id": transaction_id,
            "step": event.step,
            "type": event.type,
            "amount": event.amount,
            "name_orig": event.name_orig,
            "oldbalance_org": event.oldbalance_org,
            "newbalance_orig": event.newbalance_orig,
            "name_dest": event.name_dest,
            "oldbalance_dest": event.oldbalance_dest,
            "newbalance_dest": event.newbalance_dest,
        },
        "features": features,
        "model_version": result["model_version"],
        "feature_schema_version": result["feature_schema_version"],
        "fraud_probability": prediction["fraud_probability"],
        "risk_tier": prediction["risk_tier"],
        "threshold_review": thresholds["review"],
        "threshold_high_risk": thresholds["high_risk"],
        "inference_ms": result["inference_ms"],
        "event_ingested_at": fields["event_ingested_at"],
    }

    core_response = await http.post(
        f"{CORE_API_URL}/internal/predictions",
        headers={"X-Internal-Token": INTERNAL_API_TOKEN},
        json=core_payload,
    )

    if core_response.is_error:
        logger.error(
            "Core API rejected transaction_id=%s status=%s detail=%s",
            transaction_id,
            core_response.status_code,
            core_response.text,
        )

    core_response.raise_for_status()

    # Update destination account state only after successful persistence.
    if event.type == "TRANSFER":
        new_state = update_dest_state(event, dest_state)
        await redis.eval(
            STATE_UPDATE_SCRIPT,
            2,
            state_key,
            marker_key,
            serialize_account_state(new_state),
        )

    logger.info(
        "Processed %s (%s), probability=%.6f, risk=%s",
        transaction_id,
        event.type,
        prediction["fraud_probability"],
        prediction["risk_tier"],
    )


def _is_non_retryable(exc: Exception) -> bool:
    """Return True for malformed payloads or permanent 4xx rejections (API_CONTRACT 6, 8)."""
    if isinstance(exc, (KeyError, ValueError, TypeError)):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in NON_RETRYABLE_STATUS_CODES
    return False


async def _move_to_dlq(
    redis: Redis,
    message_id: str,
    fields: dict[str, str],
    exc: Exception,
) -> None:
    """Dead-letter an event, advance recipient state if needed, and acknowledge."""
    await redis.xadd(
        DLQ_STREAM,
        {
            "source_message_id": message_id,
            "transaction_id": fields.get("transaction_id", "unknown"),
            "error": str(exc)[:1000],
            "failed_at": datetime.now().astimezone().isoformat(),
            "payload": json.dumps(fields),
        },
    )

    # State advances on the dead-letter path too (FEATURE_SPEC section 5, step 5).
    await advance_state_without_scoring(redis, fields)

    await redis.xack(STREAM, GROUP, message_id)

    # DLQ delivery and acknowledgement succeeded; cleanup is best-effort.
    try:
        await redis.hdel(RETRY_HASH, message_id)
    except Exception:
        logger.exception(
            "Could not clear DLQ retry counter for message_id=%s",
            message_id,
        )


async def handle_message(
    redis: Redis,
    http: httpx.AsyncClient,
    message_id: str,
    fields: dict[str, str],
) -> None:
    """Process, acknowledge, retry with backoff, or dead-letter one PaySim message."""
    try:
        await process_message(
            redis,
            http,
            message_id,
            fields,
        )

        # Acknowledge only after successful processing.
        await redis.xack(STREAM, GROUP, message_id)

        # Cleanup is best-effort after acknowledgement.
        try:
            await redis.hdel(RETRY_HASH, message_id)
        except Exception:
            logger.exception(
                "Could not clear retry counter for message_id=%s",
                message_id,
            )

    except Exception as exc:
        if _is_non_retryable(exc):
            logger.error(
                "Message %s failed with non-retryable error; moving to DLQ: %s",
                message_id,
                exc,
            )
            await _move_to_dlq(redis, message_id, fields, exc)
            return

        attempts = await redis.hincrby(
            RETRY_HASH,
            message_id,
            1,
        )

        logger.exception(
            "Message %s failed, attempt %s/%s",
            message_id,
            attempts,
            MAX_RETRIES,
        )

        if attempts >= MAX_RETRIES:
            await _move_to_dlq(redis, message_id, fields, exc)
        else:
            delay = min(2 ** (attempts - 1), 5)
            logger.warning(
                "Retrying PaySim message %s in %s seconds",
                message_id,
                delay,
            )
            await asyncio.sleep(delay)



async def main() -> None:
    redis_client = Redis.from_url(
        REDIS_URL,
        decode_responses=True,
        socket_timeout=10,
        socket_connect_timeout=5,
    )
    await redis_client.ping()

    try:
        await redis_client.xgroup_create(
            STREAM,
            GROUP,
            id="0-0",
            mkstream=True,
        )
    except ResponseError as exc:
        if "BUSYGROUP" not in str(exc):
            raise

    timeout = httpx.Timeout(30.0, connect=5.0)

    try:
        async with httpx.AsyncClient(timeout=timeout) as http:
            logger.info(
                "Consumer started: stream=%s group=%s consumer=%s",
                STREAM,
                GROUP,
                CONSUMER,
            )

            # Redis XAUTOCLAIM scan cursor; retained between loop iterations.
            claim_cursor = "0-0"

            while True:
                try:
                    # First reclaim stale pending messages assigned to
                    # another consumer identity.
                    claim_result = await redis_client.xautoclaim(
                        STREAM,
                        GROUP,
                        CONSUMER,
                        PENDING_MIN_IDLE_MS,
                        start_id=claim_cursor,
                        count=XAUTOCLAIM_COUNT,
                    )

                    claim_cursor = claim_result[0]
                    claimed_entries = claim_result[1]
                    deleted_pending_ids = (
                        claim_result[2] if len(claim_result) > 2 else []
                    )

                    # Redis 7.2+ reports pending IDs whose stream entries
                    # have already been deleted. Clear their retry counters.
                    if deleted_pending_ids:
                        await redis_client.hdel(
                            RETRY_HASH,
                            *deleted_pending_ids,
                        )

                    if claimed_entries:
                        logger.warning(
                            "Reclaimed %s stale pending PaySim message(s)",
                            len(claimed_entries),
                        )
                        messages = [(STREAM, claimed_entries)]
                    else:
                        # If no stale message was reclaimed, recover pending
                        # messages assigned to this consumer identity.
                        messages = await redis_client.xreadgroup(
                            GROUP,
                            CONSUMER,
                            {STREAM: "0"},
                            count=1,
                        )

                    # Redis may return a stream containing zero entries.
                    has_messages = any(
                        entries for _, entries in messages
                    )

                    # If no pending messages, read a new event.
                    if not has_messages:
                        messages = await redis_client.xreadgroup(
                            GROUP,
                            CONSUMER,
                            {STREAM: ">"},
                            count=1,
                            block=5000,
                        )

                        has_messages = any(
                            entries for _, entries in messages
                        )

                    if not has_messages:
                        continue

                    for _, entries in messages:
                        for message_id, fields in entries:
                            await handle_message(
                                redis_client,
                                http,
                                message_id,
                                fields,
                            )
                except asyncio.CancelledError:
                    raise

                except Exception:
                    logger.exception("Consumer loop error")
                    await asyncio.sleep(2)

    finally:
        await redis_client.aclose()


if __name__ == "__main__":
    asyncio.run(main())
