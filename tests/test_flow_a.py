"""Flow A pieces: replay producer, dead-letter state handling, and the Redis store (FEATURE_SPEC test 5).

The first three groups use fakes. The last test needs a real Redis (compose Redis on localhost:6379;
override with REDIS_TEST_URL) and skips itself when none answers. It works in database 15 under its
own key prefix, and deletes only its own keys.
"""

import asyncio
import csv
import importlib.util
import json
import os
import random
from datetime import datetime
from pathlib import Path

import pytest

from shared.features.core import (
    AccountState,
    DictStore,
    TransactionEvent,
    process_event,
)
from shared.features.redis_store import (
    RedisStore,
    account_key,
    load_account_state,
    processed_key,
    serialize_account_state,
)

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("INTERNAL_API_TOKEN", "unit-test-token-0123456789")


def _load(name: str, relpath: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / relpath)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


producer = _load("flow_a_producer", "workers/paysim_replay_producer.py")
consumer = _load("flow_a_consumer", "workers/paysim_fraud_consumer.py")

ROW = {
    "source_row_index": "6040750",
    "step": "490",
    "type": "CASH_OUT",
    "amount": "497088.93",
    "nameOrig": "C448055960",
    "oldbalanceOrg": "631119.0",
    "newbalanceOrig": "134030.07",
    "nameDest": "C1806570454",
    "oldbalanceDest": "0.0",
    "newbalanceDest": "497088.93",
}


# ---------------------------------------------------------------- producer
class FakePipeline:
    def __init__(self, sink):
        self.sink = sink

    def xadd(self, stream, event):  # buffered in redis-py; the order is what matters here
        self.sink.append((stream, event))

    async def execute(self):
        return []


class FakeProducerRedis:
    published: list = []

    @classmethod
    def from_url(cls, *args, **kwargs):
        return cls()

    async def ping(self):
        return True

    def pipeline(self, transaction=False):
        return FakePipeline(self.published)

    async def xadd(self, stream, event):
        self.published.append((stream, event))

    async def aclose(self):
        return None


def _write_replay_csv(path: Path, n: int) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(ROW))
        writer.writeheader()
        for i in range(n):
            writer.writerow({**ROW, "source_row_index": str(6040750 + i)})


def test_make_event_content():
    event = producer.make_event(ROW)  # the one-argument call the loop makes
    assert event["transaction_id"] == "paysim:6040750"
    assert event["type"] == "CASH_OUT" and event["amount"] == "497088.93"
    assert not {"isFraud", "isFlaggedFraud", "is_fraud"} & set(event)  # D-21: no label in the live path
    assert datetime.fromisoformat(event["event_ingested_at"]).tzinfo is not None


@pytest.mark.parametrize("rate", [0.0, 1000.0])
def test_producer_publishes_in_row_order_and_honours_limit(tmp_path, monkeypatch, rate):
    csv_path = tmp_path / "events.csv"
    _write_replay_csv(csv_path, 5)
    FakeProducerRedis.published = []
    monkeypatch.setattr(producer, "Redis", FakeProducerRedis)
    monkeypatch.setattr(producer, "CSV_PATH", csv_path)
    monkeypatch.setattr(producer, "MAX_EVENTS", 3)
    monkeypatch.setattr(producer, "BATCH_SIZE", 2)
    monkeypatch.setattr(producer, "RATE", rate)

    asyncio.run(producer.main())

    ids = [event["transaction_id"] for _, event in FakeProducerRedis.published]
    assert ids == ["paysim:6040750", "paysim:6040751", "paysim:6040752"]
    assert {stream for stream, _ in FakeProducerRedis.published} == {producer.STREAM}


# ---------------------------------------------------------------- dead-letter path
class FakeConsumerRedis:
    """Just enough of redis.asyncio.Redis for handle_message. eval() mimics STATE_UPDATE_SCRIPT."""

    def __init__(self):
        self.kv, self.hashes, self.streams, self.acked = {}, {}, {}, []

    async def get(self, key):
        return self.kv.get(key)

    async def eval(self, script, numkeys, *args):
        keys, argv = args[:numkeys], args[numkeys:]
        if keys[1] in self.kv:
            return 0
        self.kv[keys[0]], self.kv[keys[1]] = argv[0], "1"
        return 1

    async def hincrby(self, name, key, amount):
        self.hashes.setdefault(name, {})
        self.hashes[name][key] = self.hashes[name].get(key, 0) + amount
        return self.hashes[name][key]

    async def hdel(self, name, *keys):
        for key in keys:
            self.hashes.get(name, {}).pop(key, None)

    async def xadd(self, stream, fields):
        self.streams.setdefault(stream, []).append(fields)

    async def xack(self, stream, group, message_id):
        self.acked.append(message_id)


def _fields(tx_type="TRANSFER", tx_id="paysim:1", dest="C-DEST"):
    return {
        "transaction_id": tx_id, "step": "10", "type": tx_type, "amount": "100.5",
        "name_orig": "C-ORIG", "oldbalance_org": "500.0", "newbalance_orig": "399.5",
        "name_dest": dest, "oldbalance_dest": "0.0", "newbalance_dest": "100.5",
        "event_ingested_at": "2026-12-16T00:00:00+00:00",
    }


def test_dead_letter_advances_recipient_state_once():
    redis = FakeConsumerRedis()
    fields = _fields()
    asyncio.run(consumer.advance_state_without_scoring(redis, fields))
    asyncio.run(consumer.advance_state_without_scoring(redis, fields))  # a repeat must change nothing
    state = load_account_state(redis.kv[account_key("C-DEST")])
    assert state == AccountState(inbound=((10, 100.5),), inbound_total=1)
    assert processed_key("paysim:1") in redis.kv


def test_dead_letter_leaves_other_types_and_garbage_alone():
    redis = FakeConsumerRedis()
    asyncio.run(consumer.advance_state_without_scoring(redis, _fields("CASH_OUT")))
    asyncio.run(consumer.advance_state_without_scoring(redis, {"transaction_id": "x", "step": "oops"}))
    assert redis.kv == {}


def test_handle_message_dead_letters_then_advances_state_then_acks(monkeypatch):
    async def always_fails(*args, **kwargs):
        raise RuntimeError("inference unavailable")

    monkeypatch.setattr(consumer, "process_message", always_fails)
    redis = FakeConsumerRedis()
    redis.hashes[consumer.RETRY_HASH] = {"1-0": consumer.MAX_RETRIES - 1}  # this is the last attempt

    asyncio.run(consumer.handle_message(redis, None, "1-0", _fields()))

    assert len(redis.streams[consumer.DLQ_STREAM]) == 1
    assert json.loads(redis.streams[consumer.DLQ_STREAM][0]["payload"])["transaction_id"] == "paysim:1"
    assert load_account_state(redis.kv[account_key("C-DEST")]).inbound_total == 1
    assert redis.acked == ["1-0"]


# ---------------------------------------------------------------- real Redis (FEATURE_SPEC test 5)
def _synthetic_events() -> list[TransactionEvent]:
    rng = random.Random(7)
    types = ["TRANSFER", "CASH_OUT", "PAYMENT", "TRANSFER", "CASH_IN", "DEBIT"]
    events = []
    for step in range(0, 90):  # long enough to cross the 24-step window several times
        for _ in range(rng.randint(1, 6)):
            events.append(TransactionEvent(
                step=step, type=rng.choice(types), amount=rng.uniform(1, 5e5),
                name_orig=f"O{rng.randint(0, 50)}", oldbalance_org=rng.uniform(0, 1e6),
                newbalance_orig=rng.choice([0.0, rng.uniform(0, 1e6)]),
                name_dest=f"D{rng.randint(0, 8)}", oldbalance_dest=rng.choice([0.0, 12.5]),
                newbalance_dest=rng.uniform(0, 1e6),
            ))
    return events


def test_batch_equals_stream_through_real_redis():
    redis_module = pytest.importorskip("redis")
    client = redis_module.Redis.from_url(
        os.getenv("REDIS_TEST_URL", "redis://localhost:6379/15"), decode_responses=True
    )
    try:
        client.ping()
    except Exception:
        pytest.skip("no Redis reachable for the real-store parity test")

    prefix = "test:flowa:state:"

    def cleanup():
        for key in list(client.scan_iter(match=prefix + "*")):
            client.delete(key)

    cleanup()
    try:
        store = RedisStore(client, prefix=prefix)
        assert store.get("never-seen").inbound_total == 0
        assert list(client.scan_iter(match=prefix + "*")) == []  # get() must not create keys

        batch_store, scored = DictStore(), 0
        for event in _synthetic_events():
            expected = process_event(event, batch_store)
            actual = process_event(event, store)
            assert actual == expected  # exact float equality, as in S1-09
            scored += expected is not None
        assert scored > 100
        # what is stored is exactly what the helpers describe
        name = next(iter(batch_store.data))
        assert client.get(account_key(name, prefix)) == serialize_account_state(batch_store.data[name])
    finally:
        cleanup()