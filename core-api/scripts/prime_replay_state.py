"""Prime Redis with the recipient state at the replay boundary (FEATURE_SPEC D6) and record the run.

What it does
  1. One chronological pass over the PaySim rows BEFORE the replay pool (row_start in
     docs/split_boundaries.json) with the shared feature function: the account state at the boundary.
     The label columns are never loaded.
  2. Copies the state of the replay pool's recipient accounts (recipients of TRANSFER and CASH_OUT rows;
     only accounts with a prior inbound TRANSFER have a non-empty state) into Redis, in the layout the
     consumer reads (shared/features/redis_store.py).
  3. Measures Redis memory before and after (the figure FEATURE_SPEC section 6.2 left unmeasured).
  4. With --verify (closes the open box of S1-09): streams the whole replay pool through a SECOND copy
     of the state (other key prefix, so the real keys are not touched) with the consumer's call order,
     and compares it with the batch features. The maximum absolute difference must be exactly 0.0.
     It also checks that data/replay/paysim_replay_events.csv equals the same rows of the PaySim data.
  5. Inserts one etl_runs row (kind 'replay_priming'), ok or failed.

Run from the repository root, .venv active, Postgres and Redis up, consumer STOPPED:
    $env:PYTHONPATH = ".;core-api"
    python core-api\\scripts\\prime_replay_state.py --reset --verify

--reset deletes the Flow A keys in Redis (state, processed markers, the stream, the dead-letter stream,
the retry counters) so a run starts clean. Without it the script refuses to overwrite existing state.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for _path in (ROOT, ROOT / "core-api"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import redis  # noqa: E402
from dotenv import load_dotenv  # noqa: E402

from shared.features.batch import build_feature_table  # noqa: E402
from shared.features.core import (  # noqa: E402
    FEATURE_NAMES,
    FEATURE_SCHEMA_VERSION,
    PAYSIM_COLUMN_MAP,
    SCORED_TYPES,
    TransactionEvent,
    compute_features,
    update_dest_state,
)
from shared.features.redis_store import (  # noqa: E402
    PROCESSED_PREFIX,
    STATE_PREFIX,
    RedisStore,
    account_key,
    serialize_account_state,
)

PAYSIM_PARQUET = ROOT / "data" / "cache" / "paysim.parquet"
PAYSIM_CSV = ROOT / "data" / "raw" / "paysim.csv"
EVENTS_CSV = ROOT / "data" / "replay" / "paysim_replay_events.csv"
SPLITS_JSON = ROOT / "docs" / "split_boundaries.json"
S1_09_JSON = ROOT / "docs" / "results" / "s1_09_feature_run.json"

PARITY_PREFIX = "parity:paysim:state:"  # the verification copy; never read by the consumer
FLOW_A_STREAM_KEYS = ["fraud:paysim:transactions", "fraud:paysim:failed", "fraud:paysim:retries"]

SRC_COLUMNS = list(PAYSIM_COLUMN_MAP)  # PaySim names, no label columns
DST_COLUMNS = [PAYSIM_COLUMN_MAP[c] for c in SRC_COLUMNS]


def log(message: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {message}", flush=True)


def load_frame() -> pd.DataFrame:
    """The nine feature columns of PaySim in original row order. isFraud / isFlaggedFraud are not read."""
    if PAYSIM_PARQUET.is_file():
        df = pd.read_parquet(PAYSIM_PARQUET, columns=SRC_COLUMNS)
    elif PAYSIM_CSV.is_file():
        df = pd.read_csv(PAYSIM_CSV, usecols=SRC_COLUMNS)
    else:
        raise FileNotFoundError(f"Neither {PAYSIM_PARQUET} nor {PAYSIM_CSV} exists")
    return df[SRC_COLUMNS].reset_index(drop=True)


def replay_boundary() -> tuple[int, int]:
    replay = json.loads(SPLITS_JSON.read_text(encoding="utf-8"))["splits"]["replay"]
    return int(replay["row_start"]), int(replay["rows"])


def check_events_file(tail: pd.DataFrame, row_start: int) -> dict:
    """Does the file the producer reads hold exactly the replay rows of the PaySim data?"""
    events = pd.read_csv(EVENTS_CSV, float_precision="round_trip")
    result = {
        "rows_match": len(events) == len(tail),
        "first_index_matches": bool(len(events)) and int(events["source_row_index"].iloc[0]) == row_start,
        "indices_match": bool(np.array_equal(events["source_row_index"].to_numpy(), tail.index.to_numpy())),
        "has_label_column": bool({"isFraud", "isFlaggedFraud"} & set(events.columns)),
    }
    if result["rows_match"]:
        numeric = ["step", "amount", "oldbalanceOrg", "newbalanceOrig", "oldbalanceDest", "newbalanceDest"]
        text = ["type", "nameOrig", "nameDest"]
        result["values_match"] = all(
            np.array_equal(events[c].to_numpy(), tail[c].to_numpy()) for c in numeric
        ) and all(
            np.array_equal(events[c].astype(str).to_numpy(), tail[c].astype(str).to_numpy()) for c in text
        )
    else:
        result["values_match"] = False
    result["ok"] = (
        result["rows_match"] and result["first_index_matches"] and result["indices_match"]
        and result["values_match"] and not result["has_label_column"]
    )
    return result


def used_memory(r) -> int:
    return int(r.info("memory")["used_memory"])


def delete_prefix(r, prefix: str) -> int:
    keys = list(r.scan_iter(match=prefix + "*", count=10_000))
    for i in range(0, len(keys), 5_000):
        r.delete(*keys[i : i + 5_000])
    return len(keys)


def reset_flow_a(r) -> int:
    deleted = sum(delete_prefix(r, p) for p in (STATE_PREFIX, PROCESSED_PREFIX, PARITY_PREFIX))
    deleted += int(r.delete(*FLOW_A_STREAM_KEYS))
    return deleted


def prime(r, state_by_account: dict, recipients: list[str], prefix: str) -> int:
    """Write the non-empty state of each recipient. Accounts without a prior inbound TRANSFER stay absent."""
    pipe = r.pipeline(transaction=False)
    written = 0
    for name in recipients:
        state = state_by_account.get(name)
        if state is None or state.inbound_total == 0:
            continue
        pipe.set(account_key(name, prefix), serialize_account_state(state))
        written += 1
        if written % 5_000 == 0:
            pipe.execute()
    pipe.execute()
    return written


def stream_through_redis(r, tail: pd.DataFrame, prefix: str) -> pd.DataFrame:
    """The consumer's call order on every scored row: read state, compute features, then update state."""
    store = RedisStore(r, prefix)
    index, rows = [], []
    for idx, *values in tail[SRC_COLUMNS].itertuples(name=None):
        event = TransactionEvent(**dict(zip(DST_COLUMNS, values)))
        if event.type not in SCORED_TYPES:
            continue
        dest = store.get(event.name_dest)
        features = compute_features(event, dest)
        new_dest = update_dest_state(event, dest)
        if new_dest is not dest:
            store.put(event.name_dest, new_dest)
        index.append(idx)
        rows.append(list(features.values()))
    return pd.DataFrame(rows, index=pd.Index(index), columns=list(FEATURE_NAMES))


def compare(batch: pd.DataFrame, streamed: pd.DataFrame) -> dict:
    if not batch.index.equals(streamed.index):
        return {"same_rows": False, "batch_rows": len(batch), "stream_rows": len(streamed), "ok": False}
    a, b = batch.to_numpy(dtype=float), streamed.to_numpy(dtype=float)
    max_diff = float(np.abs(a - b).max()) if a.size else 0.0
    return {
        "same_rows": True,
        "scored_rows": int(len(batch)),
        "max_abs_diff": max_diff,
        "bitwise_equal": bool(np.array_equal(a, b)),
        "ok": max_diff == 0.0 and bool(np.array_equal(a, b)),
    }


def run(args, details: dict) -> None:
    r = redis.Redis.from_url(args.redis_url, decode_responses=True)
    r.ping()
    details["redis_version"] = r.info("server").get("redis_version")

    if args.reset:
        details["keys_deleted_by_reset"] = reset_flow_a(r)
        log(f"Reset: deleted {details['keys_deleted_by_reset']} Flow A keys")
    elif next(iter(r.scan_iter(match=STATE_PREFIX + "*", count=1_000)), None) is not None:
        raise RuntimeError("Account state already exists in Redis. Stop the consumer and use --reset.")

    t = time.time()
    df = load_frame()
    row_start, pool_rows = replay_boundary()
    if len(df) - row_start != pool_rows:
        raise RuntimeError(f"Replay pool is {len(df) - row_start} rows in the data but {pool_rows} in split_boundaries.json")
    head, tail = df.iloc[:row_start], df.iloc[row_start:]
    details.update(
        replay_start_row=row_start, replay_rows=int(len(tail)), total_rows=int(len(df)),
        load_seconds=round(time.time() - t, 1), label_columns_loaded=False,
    )
    log(f"Loaded {len(df):,} rows (feature columns only); replay pool starts at row {row_start:,}")

    events_check = check_events_file(tail, row_start)
    details["events_file_check"] = events_check
    log(f"Replay events file equals the PaySim replay rows: {events_check['ok']}")
    if not events_check["ok"]:
        raise RuntimeError(f"data/replay/paysim_replay_events.csv does not match the data: {events_check}")

    t = time.time()
    _, store = build_feature_table(head, validate=False)  # trusted path, same result as validated (S1-09 F5)
    details["boundary_pass_seconds"] = round(time.time() - t, 1)
    details["accounts_in_state_at_boundary"] = len(store.data)
    log(f"Boundary state built: {len(store.data):,} accounts in {details['boundary_pass_seconds']} s")

    scored = tail["type"].isin(list(SCORED_TYPES))
    recipients = tail.loc[scored, "nameDest"].unique().tolist()
    details["scored_replay_rows"] = int(scored.sum())
    details["replay_recipients"] = len(recipients)

    mem_before = used_memory(r)
    primed = prime(r, store.data, recipients, STATE_PREFIX)
    mem_after = used_memory(r)
    details.update(
        primed_accounts=primed,
        redis_used_memory_before_bytes=mem_before,
        redis_used_memory_after_bytes=mem_after,
        redis_memory_delta_bytes=mem_after - mem_before,
        redis_bytes_per_primed_account=round((mem_after - mem_before) / primed, 1) if primed else None,
    )
    log(f"Primed {primed:,} of {len(recipients):,} recipient accounts; Redis memory +{(mem_after - mem_before) / 1e6:.2f} MB")

    if S1_09_JSON.is_file():
        expected = json.loads(S1_09_JSON.read_text(encoding="utf-8"))["parity"]
        details["matches_s1_09_counts"] = (
            primed == expected["primed_accounts"] and len(recipients) == expected["replay_recipients"]
        )
        details["s1_09_primed_accounts"] = expected["primed_accounts"]
        details["s1_09_replay_recipients"] = expected["replay_recipients"]
        log(f"Counts equal the S1-09 run (50,325 primed / 119,253 recipients): {details['matches_s1_09_counts']}")

    if args.verify:
        t = time.time()
        prime(r, store.data, recipients, PARITY_PREFIX)  # second copy, before the batch pass changes `store`
        batch_features, _ = build_feature_table(tail, store=store, validate=True)
        streamed = stream_through_redis(r, tail, PARITY_PREFIX)
        delete_prefix(r, PARITY_PREFIX)
        parity = compare(batch_features, streamed)
        parity["seconds"] = round(time.time() - t, 1)
        details["redis_parity"] = parity
        log(f"Real-Redis parity: {parity}")
        if not parity["ok"]:
            raise RuntimeError(f"Redis stream features differ from the batch features: {parity}")

    details["state_keys_in_redis"] = sum(1 for _ in r.scan_iter(match=STATE_PREFIX + "*", count=10_000))


async def record_run(status: str, started: datetime, finished: datetime, details: dict) -> None:
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.db import get_engine
    from app.models.audit import EtlRun

    engine = get_engine()
    try:
        async with async_sessionmaker(engine, expire_on_commit=False)() as session:
            session.add(
                EtlRun(
                    kind="replay_priming",
                    feature_schema_version=FEATURE_SCHEMA_VERSION,
                    status=status,
                    started_at=started,
                    finished_at=finished,
                    details=details,
                )
            )
            await session.commit()
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reset", action="store_true", help="delete the Flow A keys in Redis first")
    parser.add_argument("--verify", action="store_true", help="also run the real-Redis parity check (a few minutes)")
    parser.add_argument("--no-db", action="store_true", help="do not write the etl_runs row")
    parser.add_argument("--redis-url", default=None, help="default: REDIS_URL from .env, else redis://localhost:6379/0")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env", override=False)
    args.redis_url = args.redis_url or os.getenv("REDIS_URL", "redis://localhost:6379/0")

    started = datetime.now(timezone.utc)
    details: dict = {"flags": {"reset": args.reset, "verify": args.verify}}
    failure: Exception | None = None
    try:
        run(args, details)
    except Exception as exc:  # recorded below, then re-raised
        failure = exc
        details["error"] = f"{type(exc).__name__}: {exc}"[:500]
    finished = datetime.now(timezone.utc)
    status = "failed" if failure else "ok"

    if not args.no_db:
        try:
            safe_details = json.loads(json.dumps(details, default=str))  # JSONB needs plain JSON types
            asyncio.run(record_run(status, started, finished, safe_details))
            log(f"etl_runs row written (status={status})")
        except Exception as db_exc:
            log(f"WARNING: could not write the etl_runs row: {db_exc}")
    log("Summary: " + json.dumps(details, indent=2, default=str))
    if failure:
        raise failure


if __name__ == "__main__":
    main()