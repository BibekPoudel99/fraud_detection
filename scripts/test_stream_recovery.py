import asyncio
import json
import os
import uuid

from redis.asyncio import Redis


async def test_worker(redis: Redis, label: str) -> None:
    suffix = uuid.uuid4().hex[:12]
    stream = f"test:{label}:input:{suffix}"
    group = f"test:{label}:group:{suffix}"
    dlq = f"test:{label}:dlq:{suffix}"
    retry_hash = f"test:{label}:retries:{suffix}"

    old_consumer = f"{label}-old-consumer"
    new_consumer = f"{label}-recovery-consumer"

    try:
        await redis.xgroup_create(stream, group, id="0", mkstream=True)

        message_id = await redis.xadd(
            stream,
            {
                "transaction_id": f"test-{suffix}",
                "payload": json.dumps({"test": True}),
            },
        )

        # Simulate a message delivered to a worker that then disappeared.
        delivered = await redis.xreadgroup(
            group,
            old_consumer,
            {stream: ">"},
            count=1,
        )
        assert delivered and delivered[0][1][0][0] == message_id

        pending_before = await redis.xpending(stream, group)
        assert pending_before["pending"] == 1

        # Reclaim the abandoned message under a replacement consumer.
        result = await redis.xautoclaim(
            stream,
            group,
            new_consumer,
            0,
            start_id="0-0",
            count=1,
        )
        claimed = result[1]
        assert claimed and claimed[0][0] == message_id

        print(f"{label}: XAUTOCLAIM successfully reclaimed {message_id}")

        # Simulate the worker's three-attempt retry/DLQ sequence.
        for attempt in range(1, 4):
            attempts = await redis.hincrby(retry_hash, message_id, 1)
            assert attempts == attempt

            if attempts >= 3:
                await redis.xadd(
                    dlq,
                    {
                        "source_stream": stream,
                        "source_message_id": message_id,
                        "error": "isolated test failure",
                        "attempts": str(attempts),
                        "original_fields": json.dumps(claimed[0][1]),
                    },
                )
                acknowledged = await redis.xack(stream, group, message_id)
                assert acknowledged == 1
                await redis.hdel(retry_hash, message_id)

        pending_after = await redis.xpending(stream, group)
        dlq_entries = await redis.xrange(dlq)
        retry_value = await redis.hget(retry_hash, message_id)

        assert pending_after["pending"] == 0
        assert len(dlq_entries) == 1
        assert dlq_entries[0][1]["source_message_id"] == message_id
        assert dlq_entries[0][1]["attempts"] == "3"
        assert retry_value is None

        print(f"{label}: retry exhaustion reached 3 attempts")
        print(f"{label}: exactly one DLQ entry created")
        print(f"{label}: original message acknowledged; pending count is 0")
        print(f"{label}: retry counter cleaned up")

    finally:
        await redis.xgroup_destroy(stream, group)
        await redis.delete(stream, dlq, retry_hash)


async def main() -> None:
    redis_url = os.environ.get("REDIS_URL")
    if not redis_url:
        raise RuntimeError("REDIS_URL is not configured in this container.")

    redis = Redis.from_url(
        redis_url,
        decode_responses=True,
        socket_connect_timeout=5,
        socket_timeout=10,
    )

    try:
        await redis.ping()
        print("Connected to Redis.")

        await test_worker(redis, "paysim")
        await test_worker(redis, "nepse")

        print("\nALL ISOLATED REDIS RECOVERY TESTS PASSED.")

    finally:
        await redis.aclose()


if __name__ == "__main__":
    asyncio.run(main())
