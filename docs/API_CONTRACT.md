# API Contract — Inference Service

**Status:** Implemented and verified against the current backend.
**Owner:** Backend implementation.
**Last reviewed:** 14 December 2026.

This document describes the actual HTTP contract between `inference-service`, the PaySim worker, and `core-api`.

The authoritative feature definitions are in `docs/FEATURE_SPEC.md`. The authoritative request and response schemas are in `shared/schemas/predict.py`.

## 1. Architecture and responsibilities

The backend has three relevant responsibilities:

| Component | Responsibility |
|---|---|
| PaySim consumer worker | Consumes PaySim events, computes shared stateful features, calls inference, and submits decisions to core-api. |
| `inference-service` | Validates engineered features and scores them using the loaded model. |
| `core-api` | Owns PostgreSQL writes for transactions and predictions, model registry validation, and API access. |

`inference-service` is stateless with respect to transaction processing. It does not write to PostgreSQL or Redis.

The browser does not call `inference-service`. Internal service communication uses the `X-Internal-Token` header.

## 2. Current model and feature configuration

| Setting | Verified value |
|---|---|
| Model version | `random-forest-v1.0.0` |
| Algorithm | `RandomForestClassifier` |
| Feature schema | `1.0.0` |
| Feature count | 12 |
| Review threshold | `0.50` |
| High-risk threshold | `0.90` |
| Artifact validation threshold | `0.7199605876769428` |

The artifact validation threshold is a model-evaluation value. It is not the same as either runtime risk-tier threshold.

The runtime thresholds are supplied through inference-service settings. They are echoed in each successful prediction response.

The current thresholds are development configuration values and are not approved production thresholds.

The feature schema is frozen at `1.0.0`. The feature definitions and ordering are maintained in `docs/FEATURE_SPEC.md` and the model artifact.

## 3. Inference endpoint

| Property | Value |
|---|---|
| Method | `POST` |
| Path | `/predict` |
| Content type | `application/json` |
| Authentication | `X-Internal-Token` |
| Intended callers | PaySim worker and core-api |
| Maximum instances | 500 per request |
| Browser access | Not exposed |

The endpoint receives engineered features, not raw PaySim transactions.

The caller is responsible for feature engineering and state management. The inference service validates feature names and values against the loaded model artifact.

## 4. Request contract

The request contains:

- `feature_schema_version`
- `instances`, containing one or more prediction instances
- Each instance contains a `transaction_id` and a named `features` object.

Validation rules:

- Schema version must be valid semantic-version syntax.
- The schema version must match the loaded model artifact.
- Each request must contain between 1 and 500 instances.
- Transaction IDs must be unique within the request.
- Transaction IDs must be 1–64 characters and match `^[A-Za-z0-9._:-]+$`.
- Feature values must be finite JSON numbers.
- Strings, booleans, null, NaN, and Infinity are rejected.
- Unknown fields are forbidden.
- The feature names must exactly match the artifact's expected feature names.

The current feature names are:

1. `type_is_transfer`
2. `log_amount`
3. `log_orig_balance_before`
4. `amount_to_orig_balance`
5. `orig_balance_zero`
6. `orig_drained`
7. `orig_balance_error`
8. `dest_balance_error`
9. `dest_old_balance_zero`
10. `dest_new_balance_zero`
11. `dest_inbound_transfer_count_24h`
12. `dest_has_prior_inbound_transfer`

Example request:

```json
{
  "feature_schema_version": "1.0.0",
  "instances": [
    {
      "transaction_id": "ps-4821907",
      "features": {
        "type_is_transfer": 1.0,
        "log_amount": 8.5,
        "log_orig_balance_before": 9.2,
        "amount_to_orig_balance": 0.75,
        "orig_balance_zero": 0.0,
        "orig_drained": 1.0,
        "orig_balance_error": 0.0,
        "dest_balance_error": 0.0,
        "dest_old_balance_zero": 1.0,
        "dest_new_balance_zero": 0.0,
        "dest_inbound_transfer_count_24h": 0.0,
        "dest_has_prior_inbound_transfer": 0.0
      }
    }
  ]
}
```

The numeric values above are illustrative. They are not a real transaction or a model evaluation result.

The label `isFraud` must never be sent as a feature.

## 5. Successful prediction response

A successful request returns HTTP `200`.

Response fields:

| Field | Meaning |
|---|---|
| `model_version` | Version of the loaded model artifact. |
| `feature_schema_version` | Feature schema version used by the model. |
| `thresholds.review` | Runtime review threshold. |
| `thresholds.high_risk` | Runtime high-risk threshold. |
| `predictions` | Predictions corresponding to the request instances. |
| `predictions[].transaction_id` | Correlation identifier supplied by the caller. |
| `predictions[].fraud_probability` | Model output for the fraud class, in [0, 1]. |
| `predictions[].risk_tier` | `APPROVE`, `REVIEW`, or `HIGH_RISK`. |
| `inference_ms` | Processing time measured inside the inference service for the request. |

Example response:

```json
{
  "model_version": "random-forest-v1.0.0",
  "feature_schema_version": "1.0.0",
  "thresholds": {
    "review": 0.5,
    "high_risk": 0.9
  },
  "predictions": [
    {
      "transaction_id": "ps-4821907",
      "fraud_probability": 0.9731,
      "risk_tier": "HIGH_RISK"
    }
  ],
  "inference_ms": 3.4
}
```

The probability in this example is illustrative.

### Risk-tier rules

The service uses the runtime thresholds supplied through its configuration:

| Condition | Risk tier |
|---|---|
| `p < review` | `APPROVE` |
| `review <= p < high_risk` | `REVIEW` |
| `p >= high_risk` | `HIGH_RISK` |

The shared `tier_for()` function defines the tier calculation.

The probability is the model's raw output. It must not be presented as a calibrated real-world probability of fraud.

`inference_ms` is not end-to-end processing latency. End-to-end timing requires the relevant event and decision timestamps.

## 6. Error handling for `/predict`

The following reflects the current FastAPI implementation.

| HTTP status | Condition | Response behavior | Client action |
|---|---|---|---|
| 401 | Missing or invalid internal token | Authentication error using FastAPI `detail` | Fix credentials; do not retry unchanged. |
| 409 | Feature schema version differs from the loaded model | FastAPI `detail` error | Resolve the schema/model deployment mismatch. |
| 422 | Invalid request body, invalid feature values, or feature-name mismatch | FastAPI validation or `detail` error | Correct the request; do not retry unchanged. |
| 503 | Model bundle is not ready | `detail` indicates inference model is not ready | Retry with bounded backoff. |
| 500 | Unexpected inference failure | `detail` indicates model inference failed | Apply bounded retry policy and log the failure. |

Important implementation distinction:

`shared/schemas/predict.py` defines an `ErrorResponse` model, but the current `/predict` route does not use that model for its error responses. The actual HTTP errors use FastAPI's standard `detail` response format.

In particular:
1. **Timeout:** set an explicit client timeout (starting value 2 s, configurable via `pydantic-settings`; re-tune once real latency is measured).
2. **Retryable** (connection error, timeout, 500, 503): retry with exponential backoff, a small fixed number of attempts. In Flow A, do **not** `XACK` the stream message until the prediction is written, so an unfinished message stays in the pending list and is not lost.
3. **Not retryable** (422, 409, 401): never retry, since the same request cannot succeed. In Flow A, move the event to a dead-letter stream with the error body and acknowledge it, so one bad event cannot block the consumer group.
4. **Exhausted retries:** dead-letter the same way and log it. Never drop silently.
5. **Duplicates:** retries and redeliveries can process an event twice. Member B's schema should make writes idempotent, for example a unique constraint on `(transaction_id, model_version)` in `fraud_predictions`.

- Schema-version mismatch is HTTP `409`.
- Feature-name mismatch is HTTP `422`.
- Request validation errors are HTTP `422`.
- Model-not-ready is HTTP `503`.
- Inference failure is HTTP `500`.

Clients must not assume that all these errors return a custom `code` field.

## 7. Health endpoint

| Property | Value |
|---|---|
| Method | `GET` |
| Path | `/health` |

When the model is loaded, the endpoint returns HTTP `200` with model and schema information.

Example:

```json
{
  "status": "healthy",
  "model_version": "random-forest-v1.0.0",
  "feature_schema_version": "1.0.0"
}
```

When the model bundle is not ready, the endpoint returns HTTP `503`.

The health endpoint is used by Docker Compose health checks and service readiness checks. It is not a prediction endpoint.

## 8. Client retry and delivery behavior

Callers must use explicit HTTP timeouts and bounded retries.

Retryable conditions include connection failures, timeouts, and temporary service failures such as HTTP `500` and `503`.

Non-retryable conditions include authentication errors, schema conflicts, and invalid requests.

### PaySim worker

The worker must not acknowledge a stream message before its decision has been successfully persisted through core-api.

If inference or persistence fails temporarily, the worker applies its configured retry and pending-message recovery behavior.

When retries are exhausted, the event must follow the configured dead-letter handling path rather than being silently discarded.

### core-api batch upload

The batch upload route splits inference requests into chunks of at most 500 instances.

It validates the inference response before persisting transaction and prediction records.

The upload's transaction and prediction writes are committed atomically by core-api.

## 9. Flow mapping

| Flow | Uses `/predict`? | Processing |
|---|---|---|
| A: PaySim replay | Yes | Worker computes shared features and calls inference-service. |
| B: NEPSE floorsheet | No | Separate rolling z-score and rule-based anomaly analysis. |
| C: CSV upload | Yes | core-api computes features and sends chunks to inference-service. |

Flow B is not part of the PaySim Random Forest prediction contract.

Flow C uses the shared feature implementation with fresh in-memory feature state for each upload. It does not use a persistent Redis stream state for batch uploads.

## 10. Internal prediction persistence endpoint

Flow A workers do not write directly to PostgreSQL. They submit completed decisions to core-api.

| Property | Value |
|---|---|
| Method | `POST` |
| Path | `/internal/predictions` |
| Authentication | `X-Internal-Token` |
| Network | Internal service communication |
| Database writer | core-api |

The request carries the transaction data, engineered features, model metadata, prediction, thresholds, inference duration, and event-ingestion timestamp.

The server assigns the replay source and decision-write timestamp.

### Validation

core-api validates:

- Internal authentication.
- Request schema and permitted fields.
- Registered model version.
- Feature schema version against the registered model.
- Runtime threshold metadata against the registered model.
- Risk tier against the supplied probability and thresholds.
- Transaction identity and consistency.
- Duplicate prediction identity.

An unknown model or incompatible model metadata produces HTTP `409`.

Invalid request data or inconsistent risk-tier information produces HTTP `422`.

Invalid internal authentication produces HTTP `401`.

### Idempotency

The database uses the transaction/model identity to prevent duplicate predictions.

| Situation | Response |
|---|---|
| New prediction inserted | HTTP `201`, `created: true` |
| Existing identical prediction | HTTP `200`, `created: false` |

A repeated transaction identifier must not silently overwrite different transaction data.

The worker should acknowledge its stream message only after this persistence operation succeeds.

### Timestamp semantics

The event-ingestion timestamp is supplied by the worker.

The decision-write timestamp is assigned by core-api when the decision is persisted.

The difference between these timestamps can be used to measure the application's observed event-to-decision interval. It must not be confused with the inference service's `inference_ms`.

## 11. Security

- Internal service requests use `X-Internal-Token`.
- The inference service validates the token using constant-time comparison.
- The inference service is not exposed as a browser-facing endpoint.
- The internal token must be configured through environment settings.
- Secrets must not be committed to Git or included in documentation examples.
- The inference container receives only the environment values it requires.

## 12. Mock inference service

`tools/mock_inference.py` is a development mock, not the actual model service.

It returns synthetic probabilities and uses mock-only thresholds of `0.30` and `0.80`.

It may be used for isolated client development, but it must not be used for the final backend demonstration or reported as model output.
## 13. Additions (accepted by Bibek, 5 Dec 2026, decision D-6, and the 401 and /health additions (13 Dec 2026).)

The real service uses the registered model version and its configured runtime thresholds.

## 13. Contract maintenance
1. **`GET /health`** on `inference-service`: returns 200 once the model is loaded, 503 before. Docker Compose healthchecks and `depends_on: condition: service_healthy` need something to poll. README says "`/predict` only", which I read as "only model functionality", but you may read it more strictly.
2. **Shared secret between services:** a header such as `X-Internal-Token`, value from `.env` via `pydantic-settings`, checked by `inference-service`. The network is already internal, so this is defence in depth, and a cheap answer to "what stops another container calling `/predict`?" in the viva.  **Decided (D-16):** the token is checked on `POST /predict` only, compared in constant time; a missing or wrong token gives `401` with `ErrorResponse` code `UNAUTHORIZED`. `GET /health` needs no token and returns `{"status": "ok"}` (200) or an `ErrorResponse` with `MODEL_NOT_LOADED` (503), so a Compose healthcheck does not need the secret.

Changes to the request or response schema must be reviewed together with:

- `shared/schemas/predict.py`
- `inference-service`
- PaySim worker client behavior
- core-api batch upload behavior
- `docs/API_CONTRACT.md`
- relevant tests

Feature-definition changes require a corresponding feature schema version decision and compatible model artifact.

The frozen schema `1.0.0` must not be changed casually. A schema change requires coordinated feature, model, inference, and caller updates.

## 14. Verified implementation references

The contract is grounded in the following implementation files:

| File | Responsibility |
|---|---|
| `inference-service/app/main.py` | `/health`, `/predict`, authentication, validation, scoring, and error handling. |
| `inference-service/app/model_loader.py` | Model artifact and feature schema compatibility. |
| `shared/schemas/predict.py` | Pydantic request and response models and risk-tier logic. |
| `shared/features/core.py` | Frozen shared feature schema and feature computation. |
| `core-api/app/routers/internal_predictions.py` | Internal prediction validation and persistence. |
| `core-api/app/routers/batch_uploads.py` | CSV validation, feature generation, inference calls, and batch persistence. |
| `core-api/app/bootstrap.py` | Development model registry metadata. |

This contract describes the verified development backend. It does not claim production certification, a service-level agreement, or a guaranteed throughput or latency target.
