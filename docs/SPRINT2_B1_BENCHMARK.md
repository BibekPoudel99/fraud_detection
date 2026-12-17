# Sprint 2 B1 - Prediction Log Benchmark

**Status:** Local benchmark evidence
**Date:** 17 December 2026

## Test conditions

- Dataset: 100,000 prediction rows in an isolated PostgreSQL test database.
- Endpoint: prediction-log API, exercised through the in-process ASGI application.
- Response: HTTP 200; total matching rows reported as 100,000; page size 100.
- The measured route test excludes external network and nginx proxy overhead.
- Prediction feature payloads were not included in the response.

## Measured results

| Measurement | Result |
|---|---:|
| Median | 40.52 ms |
| P95 | 49.89 ms |
| Minimum | 35.65 ms |
| Maximum | 63.95 ms |

The measured local route response was below one second in this test.
These figures describe this specific isolated, in-process test only. They
are not a production throughput claim, network latency measurement, or SLA.

## Reproduction context

The benchmark used the local 100,000-row isolated database and the B1
prediction-log route. Preserve the benchmark script and its output with
the associated backend PR evidence if available. Re-run under a different
environment before comparing performance between machines or deployments.
