# Flow A: priming cost and decision latency (S1-23, S1-24)

Measured on 16 Dec 2026 on the development machine (Windows 10, Docker Desktop, all services on one host,
one consumer instance, model xgb-0001, feature schema 1.0.0).

## Priming (`core-api/scripts/prime_replay_state.py --reset`)

| quantity | value |
|---|---|
| accounts in state at the replay boundary (row 6,040,750) | 222,621 |
| distinct recipients of the replay pool's scored rows | 119,253 |
| recipient accounts primed (non-empty state) | 50,325 (equals the S1-09 run) |
| boundary pass | 62.9 s |
| Redis `used_memory` before / after | 1,614,472 / 11,974,136 bytes |
| increase | 10,359,664 bytes (10.36 MB), about 206 bytes per primed account |
| Redis version | 7.4.12 |

The figure covers the 50,325 state keys only. The processed-marker keys the consumer adds per TRANSFER were not measured.

## Decision latency (paced replay)

Replay producer at 10 events per second, 3,000 events (about 5 minutes), one consumer.
Latency = `decision_written_at` (set by core-api when the decision is persisted) minus `event_ingested_at`
(set by the producer when the event is published); both clocks are on the same host.

| quantity | value |
|---|---|
| scored predictions written in the window | 1,221 |
| end to end: median / p95 / maximum | 11.3 ms / 13.4 ms / 655.8 ms |
| inference inside inference-service: median / p95 | 2.1 ms / 2.7 ms |
| after the run: consumer lag / pending / dead-lettered | 0 / 0 / 0 |

Rows repeated from an earlier smoke run were answered as idempotent duplicates and are not in the window.

## Reading it

- It is valid only at this rate. At 10 events per second the consumer was not saturated. Capacity was
  not measured, so no throughput figure is claimed.
- The maximum is about 49 times the p95. Its cause was not investigated, and the number of rows above
  100 ms was not queried.
- Browser delivery through the WebSocket path is implemented, but is not included in these latency measurements.
- One run, one machine. No service-level or production claim follows.

Claim wording for the report: "On the development machine, at 10 events per second with a single consumer,
the median time from event publication to a persisted decision was 11.3 ms (95th percentile 13.4 ms,
maximum 655.8 ms, 1,221 scored events)."