from pathlib import Path
import re
import shutil

path = Path("workers/nepse_anomaly_consumer.py")
source = path.read_text(encoding="utf-8")

backup = Path("workers/nepse_anomaly_consumer.py.before_xautoclaim.bak")
if not backup.exists():
    shutil.copy2(path, backup)

# 1. Add XAUTOCLAIM configuration.
anchor = 'RETRY_HASH = "nepse:consumer:retries"\n'
addition = (
    'RETRY_HASH = "nepse:consumer:retries"\n'
    'PENDING_MIN_IDLE_MS = int(os.getenv("NEPSE_PENDING_MIN_IDLE_MS", "60000"))\n'
    'XAUTOCLAIM_COUNT = 1\n'
)
if source.count(anchor) != 1:
    raise SystemExit("Expected exactly one RETRY_HASH declaration; no changes made.")
source = source.replace(anchor, addition, 1)

# 2. Add the stale-message recovery helper.
anchor = "async def ensure_consumer_group"
helper = '''async def claim_stale_messages(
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


'''
if source.count(anchor) != 1:
    raise SystemExit("Expected exactly one ensure_consumer_group function; no changes made.")
source = source.replace(anchor, helper + anchor, 1)

# 3. Replace the main loop while preserving startup and shutdown.
pattern = r"        while True:\n.*?(?=\n    finally:\n        await redis\.aclose\(\))"
replacement = '''        claim_cursor = "0-0"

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
                    await handle_message(redis, stream_id, fields)'''

updated, count = re.subn(pattern, replacement, source, count=1, flags=re.DOTALL)
if count != 1:
    raise SystemExit("Could not uniquely locate the main loop; no changes written.")

if "claim_cursor = " in source:
    raise SystemExit("A claim cursor already exists; refusing to apply duplicate patch.")

path.write_text(updated, encoding="utf-8")
print(f"Updated: {path}")
print(f"Backup:  {backup}")
