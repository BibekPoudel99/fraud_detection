"""shared/features/redis_store.py - the Redis layout of the per-recipient account state.

ONE definition of the key and the JSON format. The Flow A consumer, the priming ETL and the
tests all import it from here, so they cannot silently disagree (FEATURE_SPEC section 5).

  state key      fraud:paysim:state:<sha256 of the account name>
  state value    {"inbound": [[step, amount], ...], "inbound_total": n}
  marker key     fraud:paysim:processed:<sha256 of the transaction_id>   (consumer only)

This module does not import redis: RedisStore takes any synchronous client that has
get(key) and set(key, value). JSON round-trips Python floats exactly, which is what the
bit-for-bit parity tests rely on.
"""

from __future__ import annotations

import hashlib
import json

from .core import EMPTY_STATE, AccountState

STATE_PREFIX = "fraud:paysim:state:"
PROCESSED_PREFIX = "fraud:paysim:processed:"


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def account_key(account: str, prefix: str = STATE_PREFIX) -> str:
    return prefix + _digest(account)


def processed_key(transaction_id: str) -> str:
    return PROCESSED_PREFIX + _digest(transaction_id)


def load_account_state(raw: str | bytes | None) -> AccountState:
    if not raw:
        return EMPTY_STATE
    data = json.loads(raw)
    return AccountState(
        inbound=tuple((int(item[0]), float(item[1])) for item in data["inbound"]),
        inbound_total=int(data["inbound_total"]),
    )


def serialize_account_state(state: AccountState) -> str:
    return json.dumps({"inbound": [list(item) for item in state.inbound], "inbound_total": state.inbound_total})


class RedisStore:
    """Synchronous StateStore (shared.features.core.StateStore) over a Redis client.

    get() never creates a key. A different `prefix` gives an isolated copy (tests, parity check).
    The async consumer does not use this class; it uses the same helpers above.
    """

    def __init__(self, client, prefix: str = STATE_PREFIX) -> None:
        self._client = client
        self._prefix = prefix

    def get(self, name: str) -> AccountState:
        return load_account_state(self._client.get(account_key(name, self._prefix)))

    def put(self, name: str, state: AccountState) -> None:
        self._client.set(account_key(name, self._prefix), serialize_account_state(state))