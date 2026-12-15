import asyncio
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from redis.asyncio import Redis
from workers import nepse_anomaly_consumer as consumer


async def main():
    redis = Redis.from_url(
        "redis://localhost:6379/0",
        decode_responses=True,
        socket_connect_timeout=5,
        socket_timeout=10,
    )

    suffix = uuid.uuid4().hex[:12]
    stream = f"test:nepse:helper:{suffix}"
    group = f"test:nepse:group:{suffix}"
    old_consumer = f"nepse-old-{suffix}"
    new_consumer = f"nepse-recovery-{suffix}"

    try:
        await redis.ping()
        print("Connected to actual Redis.")

        # Point the real helper at an isolated temporary stream/group.
        consumer.INPUT_STREAM = stream
        consumer.GROUP_NAME = group
        consumer.CONSUMER_NAME = new_consumer
        consumer.PENDING_MIN_IDLE_MS = 0

        await redis.xgroup_create(
            stream,
            group,
            id="0",
            mkstream=True,
        )

        message_id = await redis.xadd(
            stream,
            {
                "event_id": f"nepse-test-{suffix}",
                "symbol": "NABIL",
                "quantity": "100",
                "amount": "50000",
            },
        )

        # Deliver to an old consumer, simulating a crashed worker.
        delivered = await redis.xreadgroup(
            group,
            old_consumer,
            {stream: ">"},
            count=1,
        )
        assert delivered and delivered[0][1][0][0] == message_id

        before = await redis.xpending(stream, group)
        assert before["pending"] == 1
        print("PASS: Message assigned to old consumer.")

        # Call the actual production helper against Redis.
        cursor, claimed = await consumer.claim_stale_messages(
            redis,
            "0-0",
        )

        assert claimed, "Helper did not reclaim the pending message."
        assert claimed[0][0] == message_id
        assert claimed[0][1]["symbol"] == "NABIL"

        pending = await redis.xpending_range(
            stream,
            group,
            min="-",
            max="+",
            count=10,
        )

        assert len(pending) == 1
        assert pending[0]["consumer"] == new_consumer

        print("PASS: Actual NEPSE helper reclaimed the old message.")
        print(f"PASS: Message ownership transferred to {new_consumer}.")
        print(f"PASS: Returned scan cursor: {cursor}")

        # Acknowledge the test message and verify no pending entries remain.
        acknowledged = await redis.xack(stream, group, message_id)
        assert acknowledged == 1

        after = await redis.xpending(stream, group)
        assert after["pending"] == 0

        print("PASS: Acknowledgement cleared the pending entry.")
        print("\nALL ACTUAL NEPSE HELPER REDIS TESTS PASSED.")

    finally:
        try:
            await redis.xgroup_destroy(stream, group)
            await redis.delete(stream)
        finally:
            await redis.aclose()


if __name__ == "__main__":
    asyncio.run(main())
