import asyncio
from unittest.mock import AsyncMock

import pytest

from workers import nepse_anomaly_consumer as consumer


MESSAGE_ID = "1234567890-0"

FIELDS = {
    "event_id": "nepse:test-001",
    "symbol": "NABIL",
    "quantity": "100",
    "amount": "50000",
}


def run(coro):
    return asyncio.run(coro)


def make_mocks():
    redis = AsyncMock()
    return redis


def patch_success(monkeypatch, redis):
    async def successful_process(redis_arg, stream_id, fields):
        # Match the real process_message acknowledgement contract.
        await redis_arg.xack(
            consumer.INPUT_STREAM,
            consumer.GROUP_NAME,
            stream_id,
        )

    process = AsyncMock(side_effect=successful_process)
    monkeypatch.setattr(consumer, "process_message", process)
    return process


def test_success_acknowledges_and_clears_retry_counter(monkeypatch):
    redis = make_mocks()
    process = patch_success(monkeypatch, redis)

    run(
        consumer.handle_message(
            redis, MESSAGE_ID, FIELDS
        )
    )

    process.assert_awaited_once_with(
        redis, MESSAGE_ID, FIELDS
    )

    # Acknowledgement belongs to process_message.
    redis.xack.assert_awaited_once_with(
        consumer.INPUT_STREAM,
        consumer.GROUP_NAME,
        MESSAGE_ID,
    )

    redis.hdel.assert_awaited_once_with(
        consumer.RETRY_HASH, MESSAGE_ID
    )
    redis.hincrby.assert_not_awaited()
    redis.xadd.assert_not_awaited()


def test_processing_failure_increments_retry_without_acknowledging(
    monkeypatch,
):
    redis = make_mocks()
    process = AsyncMock(
        side_effect=RuntimeError("temporary Core API failure")
    )
    monkeypatch.setattr(consumer, "process_message", process)
    redis.hincrby.return_value = 1

    sleep = AsyncMock()
    monkeypatch.setattr(consumer.asyncio, "sleep", sleep)

    run(
        consumer.handle_message(
            redis, MESSAGE_ID, FIELDS
        )
    )

    redis.hincrby.assert_awaited_once_with(
        consumer.RETRY_HASH, MESSAGE_ID, 1
    )
    redis.xadd.assert_not_awaited()
    redis.xack.assert_not_awaited()
    redis.hdel.assert_not_awaited()
    sleep.assert_awaited_once_with(1)


def test_retry_exhaustion_writes_dlq_and_acknowledges(monkeypatch):
    redis = make_mocks()
    process = AsyncMock(
        side_effect=RuntimeError("permanent processing failure")
    )
    monkeypatch.setattr(consumer, "process_message", process)
    redis.hincrby.return_value = consumer.MAX_RETRIES

    run(
        consumer.handle_message(
            redis, MESSAGE_ID, FIELDS
        )
    )

    redis.xadd.assert_awaited_once()

    args = redis.xadd.await_args.args
    kwargs = redis.xadd.await_args.kwargs

    assert args[0] == consumer.DLQ_STREAM

    dlq_fields = args[1]
    assert dlq_fields["source_stream"] == consumer.INPUT_STREAM
    assert dlq_fields["source_stream_id"] == MESSAGE_ID
    assert dlq_fields["attempts"] == str(consumer.MAX_RETRIES)
    assert "permanent processing failure" in dlq_fields["error"]

    assert kwargs["maxlen"] == 1000
    assert kwargs["approximate"] is True

    redis.xack.assert_awaited_once_with(
        consumer.INPUT_STREAM,
        consumer.GROUP_NAME,
        MESSAGE_ID,
    )

    redis.hdel.assert_awaited_once_with(
        consumer.RETRY_HASH, MESSAGE_ID
    )


def test_success_is_not_retried_if_counter_cleanup_fails(monkeypatch):
    redis = make_mocks()
    process = patch_success(monkeypatch, redis)

    redis.hdel.side_effect = RuntimeError(
        "Redis cleanup unavailable"
    )

    run(
        consumer.handle_message(
            redis, MESSAGE_ID, FIELDS
        )
    )

    process.assert_awaited_once()
    redis.xack.assert_awaited_once()
    redis.hdel.assert_awaited_once()

    redis.hincrby.assert_not_awaited()
    redis.xadd.assert_not_awaited()


def test_dlq_is_not_repeated_if_counter_cleanup_fails(monkeypatch):
    redis = make_mocks()
    process = AsyncMock(
        side_effect=RuntimeError("permanent processing failure")
    )
    monkeypatch.setattr(consumer, "process_message", process)

    redis.hincrby.return_value = consumer.MAX_RETRIES
    redis.hdel.side_effect = RuntimeError(
        "Redis cleanup unavailable"
    )

    run(
        consumer.handle_message(
            redis, MESSAGE_ID, FIELDS
        )
    )

    redis.xadd.assert_awaited_once()
    redis.xack.assert_awaited_once()
    redis.hdel.assert_awaited_once()
    redis.hincrby.assert_awaited_once()


def test_claim_stale_messages_returns_claimed_entries():
    redis = make_mocks()
    redis.xautoclaim.return_value = (
        "0-0",
        [(MESSAGE_ID, FIELDS)],
        [],
    )

    cursor, messages = run(
        consumer.claim_stale_messages(redis, "0-0")
    )

    assert cursor == "0-0"
    assert messages == [(MESSAGE_ID, FIELDS)]

    redis.xautoclaim.assert_awaited_once_with(
        consumer.INPUT_STREAM,
        consumer.GROUP_NAME,
        consumer.CONSUMER_NAME,
        consumer.PENDING_MIN_IDLE_MS,
        start_id="0-0",
        count=1,
    )
    redis.hdel.assert_not_awaited()


def test_claim_stale_messages_cleans_deleted_entry_retry_counters():
    redis = make_mocks()
    redis.xautoclaim.return_value = (
        "0-0",
        [],
        ["9999999999-0"],
    )

    cursor, messages = run(
        consumer.claim_stale_messages(redis, "0-0")
    )

    assert cursor == "0-0"
    assert messages == []

    redis.hdel.assert_awaited_once_with(
        consumer.RETRY_HASH,
        "9999999999-0",
    )
import json
from unittest.mock import AsyncMock

import pytest


class FakeResponse:
    def __init__(self, error=None):
        self.error = error

    def raise_for_status(self):
        if self.error:
            raise self.error


class FakeAsyncClient:
    def __init__(self, response=None):
        self.response = response or FakeResponse()
        self.request = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return None

    async def post(self, url, json, headers):
        self.request = {
            "url": url,
            "json": json,
            "headers": headers,
        }
        return self.response


def test_processed_duplicate_reconciles_with_core_api(monkeypatch):
    redis = make_mocks()

    event = {
        "event_id": "nepse:test-001",
        "data_source": "synthetic_demo",
        "symbol": "NABIL",
        "contract_id": "CONTRACT-001",
        "buyer_broker": 1,
        "seller_broker": 2,
        "quantity": 100,
        "amount": 50000.0,
        "rate": 500.0,
        "business_date": "2026-12-14",
        "timestamp": "2026-12-14T10:00:00+05:45",
        "raw_payload": {},
    }

    analysis = {
        "event_id": event["event_id"],
        "data_source": event["data_source"],
        "symbol": event["symbol"],
        "contract_id": event["contract_id"],
        "timestamp": event["timestamp"],
        "quantity": event["quantity"],
        "amount": event["amount"],
        "rate": event["rate"],
        "is_anomaly": True,
        "anomaly_reasons": ["quantity_zscore_threshold_exceeded"],
        "z_scores": {"quantity": 4.2, "amount": 1.1, "rate": None},
        "baseline_count": {"quantity": 10, "amount": 10, "rate": 3},
        "detection_method": "rolling_zscore_and_rules",
    }

    redis.exists.return_value = True
    redis.xrevrange.return_value = [
        (
            "100-0",
            {
                "event_id": event["event_id"],
                "analysis": json.dumps(analysis),
            },
        )
    ]

    monkeypatch.setattr(
        consumer,
        "validate_event",
        lambda fields: event,
    )

    analyze = AsyncMock()
    monkeypatch.setattr(consumer, "analyze_event", analyze)

    client = FakeAsyncClient()
    monkeypatch.setattr(
        consumer.httpx,
        "AsyncClient",
        lambda timeout: client,
    )

    run(
        consumer.process_message(
            redis,
            MESSAGE_ID,
            {"event_id": event["event_id"]},
        )
    )

    analyze.assert_not_awaited()

    assert client.request["json"] == {
        "event": event,
        "analysis": analysis,
    }

    assert client.request["url"].endswith(
        "/internal/nepse/analysis"
    )

    redis.xack.assert_awaited_once_with(
        consumer.INPUT_STREAM,
        consumer.GROUP_NAME,
        MESSAGE_ID,
    )

    redis.xrevrange.assert_awaited_once_with(
        consumer.OUTPUT_STREAM,
        max="+",
        min="-",
        count=10000,
    )

    redis.pipeline.assert_not_called()


def test_processed_duplicate_is_not_acknowledged_if_core_api_fails(
    monkeypatch,
):
    redis = make_mocks()

    event = {
        "event_id": "nepse:test-002",
        "data_source": "synthetic_demo",
        "symbol": "NABIL",
        "contract_id": "CONTRACT-002",
        "buyer_broker": 1,
        "seller_broker": 2,
        "quantity": 100,
        "amount": 50000.0,
        "rate": 500.0,
        "business_date": "2026-12-14",
        "timestamp": "2026-12-14T10:00:00+05:45",
        "raw_payload": {},
    }

    analysis = {
        "event_id": event["event_id"],
        "is_anomaly": False,
        "anomaly_reasons": [],
        "z_scores": {},
        "baseline_count": {},
        "detection_method": "rolling_zscore_and_rules",
    }

    redis.exists.return_value = True
    redis.xrevrange.return_value = [
        (
            "101-0",
            {
                "event_id": event["event_id"],
                "analysis": json.dumps(analysis),
            },
        )
    ]

    monkeypatch.setattr(
        consumer,
        "validate_event",
        lambda fields: event,
    )

    client = FakeAsyncClient(
        FakeResponse(RuntimeError("Core API unavailable"))
    )
    monkeypatch.setattr(
        consumer.httpx,
        "AsyncClient",
        lambda timeout: client,
    )

    with pytest.raises(RuntimeError, match="Core API unavailable"):
        run(
            consumer.process_message(
                redis,
                MESSAGE_ID,
                {"event_id": event["event_id"]},
            )
        )

    redis.xack.assert_not_awaited()
