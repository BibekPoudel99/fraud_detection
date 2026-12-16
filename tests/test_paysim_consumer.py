import asyncio
import os
from unittest.mock import AsyncMock

import pytest

# The worker requires this environment variable during import.
os.environ.setdefault(
    "INTERNAL_API_TOKEN",
    "test-internal-token-for-unit-tests",
)

from workers import paysim_fraud_consumer as consumer


MESSAGE_ID = "1234567890-0"
FIELDS = {
    "transaction_id": "paysim:test-001",
    "type": "TRANSFER",
    "step": "1",
}


def run(coro):
    return asyncio.run(coro)


def make_mocks():
    redis = AsyncMock()
    http = AsyncMock()
    return redis, http


def patch_success(monkeypatch):
    process = AsyncMock()
    monkeypatch.setattr(consumer, "process_message", process)
    return process


def test_success_acknowledges_and_clears_retry_counter(monkeypatch):
    redis, http = make_mocks()
    process = patch_success(monkeypatch)

    run(
        consumer.handle_message(
            redis, http, MESSAGE_ID, FIELDS
        )
    )

    process.assert_awaited_once_with(
        redis, http, MESSAGE_ID, FIELDS
    )
    redis.xack.assert_awaited_once_with(
        consumer.STREAM, consumer.GROUP, MESSAGE_ID
    )
    redis.hdel.assert_awaited_once_with(
        consumer.RETRY_HASH, MESSAGE_ID
    )
    redis.hincrby.assert_not_awaited()
    redis.xadd.assert_not_awaited()


def test_processing_failure_increments_retry_without_acknowledging(
    monkeypatch,
):
    redis, http = make_mocks()
    process = AsyncMock(
        side_effect=RuntimeError("temporary inference failure")
    )
    monkeypatch.setattr(consumer, "process_message", process)
    sleep = AsyncMock()
    monkeypatch.setattr(consumer.asyncio, "sleep", sleep)
    redis.hincrby.return_value = 1

    run(
        consumer.handle_message(
            redis, http, MESSAGE_ID, FIELDS
        )
    )

    redis.hincrby.assert_awaited_once_with(
        consumer.RETRY_HASH, MESSAGE_ID, 1
    )
    sleep.assert_awaited_once_with(1)
    redis.xadd.assert_not_awaited()
    redis.xack.assert_not_awaited()


@pytest.mark.parametrize("status_code", [401, 409, 422])
def test_non_retryable_http_error_dead_letters_immediately(
    monkeypatch, status_code
):
    import httpx

    redis, http = make_mocks()
    request = httpx.Request("POST", "http://inference-service:8001/predict")
    response = httpx.Response(status_code, request=request)
    process = AsyncMock(
        side_effect=httpx.HTTPStatusError(
            f"HTTP {status_code}", request=request, response=response
        )
    )
    monkeypatch.setattr(consumer, "process_message", process)
    sleep = AsyncMock()
    monkeypatch.setattr(consumer.asyncio, "sleep", sleep)

    run(consumer.handle_message(redis, http, MESSAGE_ID, FIELDS))

    redis.hincrby.assert_not_awaited()
    sleep.assert_not_awaited()
    redis.xadd.assert_awaited_once()
    assert redis.xadd.await_args.args[0] == consumer.DLQ_STREAM
    redis.xack.assert_awaited_once_with(
        consumer.STREAM, consumer.GROUP, MESSAGE_ID
    )


def test_malformed_event_dead_letters_immediately(monkeypatch):
    redis, http = make_mocks()
    process = AsyncMock(side_effect=ValueError("bad field"))
    monkeypatch.setattr(consumer, "process_message", process)

    run(consumer.handle_message(redis, http, MESSAGE_ID, FIELDS))

    redis.hincrby.assert_not_awaited()
    redis.xadd.assert_awaited_once()
    redis.xack.assert_awaited_once_with(
        consumer.STREAM, consumer.GROUP, MESSAGE_ID
    )


def test_retry_exhaustion_writes_dlq_and_acknowledges(monkeypatch):
    redis, http = make_mocks()
    process = AsyncMock(
        side_effect=RuntimeError("permanent processing failure")
    )
    monkeypatch.setattr(consumer, "process_message", process)
    redis.hincrby.return_value = consumer.MAX_RETRIES

    run(
        consumer.handle_message(
            redis, http, MESSAGE_ID, FIELDS
        )
    )

    redis.xadd.assert_awaited_once()
    args = redis.xadd.await_args.args
    kwargs = redis.xadd.await_args.kwargs

    assert args[0] == consumer.DLQ_STREAM

    dlq_fields = args[1]
    assert dlq_fields["source_message_id"] == MESSAGE_ID
    assert dlq_fields["transaction_id"] == FIELDS["transaction_id"]
    assert "permanent processing failure" in dlq_fields["error"]

    redis.xack.assert_awaited_once_with(
        consumer.STREAM, consumer.GROUP, MESSAGE_ID
    )
    redis.hdel.assert_awaited_once_with(
        consumer.RETRY_HASH, MESSAGE_ID
    )


def test_successful_ack_is_not_retried_if_counter_cleanup_fails(
    monkeypatch,
):
    redis, http = make_mocks()
    process = patch_success(monkeypatch)
    redis.hdel.side_effect = RuntimeError("Redis cleanup unavailable")

    run(
        consumer.handle_message(
            redis, http, MESSAGE_ID, FIELDS
        )
    )

    process.assert_awaited_once()
    redis.xack.assert_awaited_once()
    redis.hdel.assert_awaited_once()
    redis.hincrby.assert_not_awaited()
    redis.xadd.assert_not_awaited()


def test_dlq_ack_is_not_retried_if_counter_cleanup_fails(
    monkeypatch,
):
    redis, http = make_mocks()
    process = AsyncMock(
        side_effect=RuntimeError("processing failed")
    )
    monkeypatch.setattr(consumer, "process_message", process)
    redis.hincrby.return_value = consumer.MAX_RETRIES
    redis.hdel.side_effect = RuntimeError("Redis cleanup unavailable")

    run(
        consumer.handle_message(
            redis, http, MESSAGE_ID, FIELDS
        )
    )

    redis.xadd.assert_awaited_once()
    redis.xack.assert_awaited_once()
    redis.hdel.assert_awaited_once()
    redis.hincrby.assert_awaited_once()
