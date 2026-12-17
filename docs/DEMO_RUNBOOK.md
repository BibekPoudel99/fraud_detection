# Demo Runbook — Financial Transaction Monitoring and Fraud Risk Assessment



## 1. Purpose



This runbook describes how to start, verify, and demonstrate the backend platform locally.



The architecture contains three processing flows. The current demo covers Flow A and Flow C; Flow B is on hold:



- **Flow A — PaySim:** Redis Streams, shared feature processing, XGBoost inference (`xgb-0001`), and Core API persistence.

- **Flow B — NEPSE (on hold):** Synthetic floorsheet ingestion, rolling z-score and rule-based anomaly detection, and Core API persistence.

- **Flow C — CSV batch upload:** Authenticated CSV upload, validation, inference using the PaySim model, and transaction/prediction persistence.



The platform provides near-real-time monitoring and decision support. It is an educational prototype, not a production financial surveillance or automated enforcement system.

**Current scope:** NEPSE/Flow B is on hold at the project owner's direction. Do not start its producer or consumer as part of this demo. The section describing it below is retained for when that work is resumed.



## 2. Prerequisites



- Windows with PowerShell.

- Docker Desktop with Docker Compose.

- Python 3.11 virtual environment for local tests.

- Git repository checked out at the project root.
- PaySim dataset at `data/raw/paysim.csv`.
- Label-free replay pool at `data/replay/paysim_replay_events.csv`.
- Model artifact at `models/xgb-0001.joblib`; Compose mounts `./models` read-only at `/srv/models` and uses `MODEL_ARTIFACT_PATH=/srv/models/xgb-0001.joblib`.
- A configured root `.env` file.



Do not commit `.env` or share its secret values.



The `.env.example` file documents the expected configuration keys. Configure the actual environment locally before starting the services.



## 3. Start the backend



Run commands from the repository root:



```powershell

Set-Location 'D:\path\to\fraud_detection'

```



Check the Compose configuration without printing environment values:



```powershell

docker compose config --quiet

```



Start the platform services. Keep the PaySim consumer stopped until the model is registered, seed accounts are ready, and Redis state has been primed:



```powershell

docker compose up -d --build postgres redis inference-service core-api nginx

```



The PaySim consumer and replay producer are started separately after priming. There is no `full` Compose profile. NEPSE services are intentionally excluded while Flow B is on hold.



## 4. Apply database migrations



Starting containers does not automatically apply Alembic migrations.



Apply migrations explicitly:



```powershell

docker compose exec core-api alembic upgrade head

```



Verify the current revision:



```powershell

docker compose exec core-api alembic current

```



The verified project revision is:

`24b71bd6d6e3 (head)`

## 4.1 Register the model and seed local demo users

These commands are for a local development/demo database. The bootstrap operation registers the model metadata; the seed command is idempotent and requires the three role passwords to be configured in `.env`.

```powershell
docker compose exec core-api python -m app.bootstrap
docker compose exec core-api python -m scripts.seed_dev
```

## 4.2 Prime Redis before starting the PaySim consumer

The priming script uses the local dataset and host-accessible PostgreSQL/Redis URLs from `.env`. Run it from the repository root with the local virtual environment active. **`--reset` deletes Flow A Redis keys** (state, processed markers, stream, dead-letter stream, and retry counters); only use it when those demo keys can be discarded. Stop the consumer before priming.

```powershell
$env:PYTHONPATH = ".;core-api"
python core-api\scripts\prime_replay_state.py --reset --verify
docker compose up -d worker-paysim-consumer
```

Do not run the reset against Redis data that must be retained. The final clean-clone validation should use disposable local services.



## 5. Verify service health



Check container status:



```powershell

docker compose ps

```



Check Core API health:



```powershell

Invoke-RestMethod http://localhost:8080/health |

       ConvertTo-Json -Depth 5

```



Expected result:



```json

{

     "status": "ok",

     "database": "up"

}

```



Check inference health:



```powershell

Invoke-RestMethod http://localhost:8080/inference/health |

       ConvertTo-Json -Depth 5

```



Expected inference health response when the artifact is mounted and loaded:

```json
{
  "status": "ok"
}
```

The health endpoint reports readiness only. Confirm model metadata from a successful prediction response:

- Model version: `xgb-0001`
- Feature schema: `1.0.0`
- Review threshold: `0.6987002789974213`
- High-risk threshold: `0.7088562846183777`



Check worker logs:



```powershell

docker compose logs --since 10m `

       worker-paysim-consumer `

       worker-nepse-consumer

```



Check Redis consumer pending counts:



```powershell

docker compose exec -T redis redis-cli XPENDING `

       fraud:paysim:transactions paysim-fraud-v1



docker compose exec -T redis redis-cli XPENDING `

       transactions.nepse nepse-anomaly-v1

```



Check dead-letter stream lengths:



```powershell

docker compose exec -T redis redis-cli XLEN `

       fraud:paysim:failed



docker compose exec -T redis redis-cli XLEN `

       transactions.nepse.failed

```



A pending count of zero and empty dead-letter streams indicate that no messages are currently waiting for recovery or recorded as failed. They do not, by themselves, prove that every event was processed successfully.



## 6. Flow A — PaySim replay



### Dataset



The label-free PaySim replay events file is stored locally at:

`data/replay/paysim_replay_events.csv`

The Compose replay producer reads it from:

`/app/data/paysim_replay_events.csv`

The current Compose configuration sets `PAYSIM_MAX_EVENTS=0`, which publishes the entire replay pool in chronological order.

### Run a short paced replay

Start with a short paced replay so the recorded latency definition remains meaningful:

```powershell
docker compose run --rm -e PAYSIM_MAX_EVENTS=3000 -e PAYSIM_RATE=10 worker-paysim-replay
```

This publishes up to 3,000 replay rows at 10 events per second to `fraud:paysim:transactions`; the consumer filters to `TRANSFER` and `CASH_OUT` for scoring. For the entire replay pool, use `PAYSIM_MAX_EVENTS=0`; the Compose default is unpaced (`PAYSIM_RATE=0`), so do not interpret those backlog latencies as paced end-to-end latency.



The consumer performs feature processing and calls the internal inference service. Predictions are submitted to the Core API.



The replay producer is a one-shot job. Do not repeatedly execute it without considering duplicate event handling and existing Redis/database state.



### Verify results



Inspect recent consumer logs:



```powershell

docker compose logs --tail 100 worker-paysim-consumer

```



Inspect the stream:



```powershell

docker compose exec -T redis redis-cli XLEN `

       fraud:paysim:transactions

```



Check pending messages:



```powershell

docker compose exec -T redis redis-cli XPENDING `

       fraud:paysim:transactions paysim-fraud-v1

```



For database verification, transactions and predictions are linked through `transaction_id`.



## 7. Flow B — NEPSE anomaly detection

**On hold:** do not run this section as part of the current demo or completion check. It is retained for later if the project owner resumes NEPSE work.



The current NEPSE demonstration uses the synthetic fixture:



`workers/fixtures/nepse_floorsheet_sample.json`



It is explicitly marked as `synthetic_demo`.



The producer publishes fixture events to:



`transactions.nepse`



The consumer applies rolling z-score and rule-based anomaly detection. It does not use the PaySim XGBoost model.



### Run the producer



```powershell

docker compose run --rm worker-nepse-producer

```



Inspect consumer logs:



```powershell

docker compose logs --tail 100 worker-nepse-consumer

```



Check stream status:



```powershell

docker compose exec -T redis redis-cli XPENDING `

       transactions.nepse nepse-anomaly-v1



docker compose exec -T redis redis-cli XLEN `

       transactions.nepse.failed

```



### Interpretation



The NEPSE flow demonstrates anomaly detection on synthetic floorsheet events. It must not be presented as evidence of confirmed market manipulation or actual fraud.



The current implementation uses a rolling baseline window of 20, a minimum baseline of 4 observations, and a z-score threshold of 3.0.



## 8. Flow C — CSV batch upload



### Endpoint



`POST /api/batch-uploads`



The endpoint requires an authenticated `admin` or `fraud_analyst` account.

Anonymous users and `customer` accounts are not authorized to upload batches.



### Required CSV columns



The CSV must contain the following exact columns:



```csv

step,type,amount,nameOrig,oldbalanceOrg,newbalanceOrig,nameDest,oldbalanceDest,newbalanceDest

```



Supported scored transaction types:



- `TRANSFER`

- `CASH_OUT`



Other transaction types are skipped by the batch scoring process.



The following restrictions apply:



- File extension must be `.csv`.

- The file must contain all required columns.

- Unexpected or duplicate columns are rejected.

- `isFraud` and `isFlaggedFraud` label columns are rejected.

- Maximum API upload size: 25 MB.

- Maximum rows: 50,000.

- Nginx request body limit: 25 MB (`client_max_body_size 25M;`).



### Generate a small demonstration CSV



Do not upload the full 493 MB PaySim dataset.



The following Python script reads the dataset sequentially and writes a small sample containing up to five eligible transactions. It writes only the required nine columns.



Run it from PowerShell at the repository root:



```powershell

@'

import csv

from pathlib import Path



source = Path("data/raw/paysim.csv")

destination = Path("data/demo_batch.csv")



required = [

       "step",

       "type",

       "amount",

       "nameOrig",

       "oldbalanceOrg",

       "newbalanceOrig",

       "nameDest",

       "oldbalanceDest",

       "newbalanceDest",

]



if not source.is_file():

       raise SystemExit(f"Dataset not found: {source}")



written = 0



with source.open("r", newline="", encoding="utf-8") as src:

       reader = csv.DictReader(src)



       missing = set(required) - set(reader.fieldnames or [])

       if missing:

           raise SystemExit(f"Missing source columns: {sorted(missing)}")



       with destination.open("w", newline="", encoding="utf-8") as dst:

           writer = csv.DictWriter(dst, fieldnames=required)

           writer.writeheader()



           for row in reader:

               if row["type"] not in {"TRANSFER", "CASH_OUT"}:

                   continue



               writer.writerow({key: row[key] for key in required})

               written += 1



               if written >= 5:

                   break



if written == 0:

       destination.unlink(missing_ok=True)

       raise SystemExit("No eligible transactions found.")



print(f"Created {destination} with {written} rows.")

print(f"File size: {destination.stat().st_size} bytes")

'@ | python -

```



Inspect the generated file:



```powershell

Get-Content .\\data\\demo_batch.csv

```



### Authenticate and upload



Register a customer account if one is not already available:



`POST /auth/register`



Example JSON body:



```json

{

     "email": "demo-customer@example.com",

     "password": "Use-A-Strong-Local-Password"

}

```



Log in as an `admin` or `fraud_analyst` account using:

`POST /auth/login`

The server establishes a Redis-backed session using the `session` cookie. Preserve that cookie and send an allowed `Origin` header (for example `Origin: http://localhost:8080`) on authenticated `POST` requests.

Upload the generated CSV using the authenticated session:

`POST /api/batch-uploads`

Multipart form field:

`file` — `demo_batch.csv`

The endpoint returns a summary including total rows, scored rows, skipped rows, rejected rows, model version, and risk-tier counts.



Use the live response as the demonstration result. Do not assume every sample row will have the same risk classification.



### Expected persistence



Successful batch processing creates transaction records with:



`source = batch_upload`



Each successfully scored transaction has a corresponding fraud prediction.



The Core API is the database writer. The batch route uses the same inference model version as the PaySim flow.



## 9. Authentication endpoints



| Method | Endpoint | Purpose |

|---|---|---|

| POST | `/auth/register` | Create customer account |

| POST | `/auth/login` | Authenticate and establish session |

| GET | `/whoami` | Retrieve current user |

| POST | `/auth/logout` | End session |



Sessions are stored server-side in Redis. The browser receives an opaque session cookie rather than a JWT.



Never include real user passwords or session cookie values in screenshots, logs, or project documentation.



## 9.1 Analyst review workflow



The review workflow is available to users with the `admin` or `fraud_analyst` role. It supports human investigation of `replay` and `batch_upload` predictions classified as `REVIEW` or `HIGH_RISK`.



Use the authenticated PowerShell session established during analyst login. The examples assume `$analystSession` is that session and the application is available at `http://localhost:8080`.



### View the review queue



```powershell

$baseUrl = "http://localhost:8080"



$queue = Invoke-RestMethod `
    -Uri "$baseUrl/api/reviews?page=1&page_size=50" `
    -Method Get `
    -WebSession $analystSession



$queue | ConvertTo-Json -Depth 8

```



### Inspect a prediction



Use an ID returned by the review queue.



```powershell

$predictionId = 100  # Replace with an actual queue prediction ID.



$detail = Invoke-RestMethod `

    -Uri "$baseUrl/api/reviews/$predictionId" `

    -Method Get `

    -WebSession $analystSession



$detail | ConvertTo-Json -Depth 8

```



Inspect the transaction information, model version, probability, risk tier, thresholds, and review status. A model risk assessment is not proof of fraud.



### View investigation notes



```powershell

$notes = Invoke-RestMethod `

    -Uri "$baseUrl/api/reviews/$predictionId/notes" `

    -Method Get `

    -WebSession $analystSession



$notes | ConvertTo-Json -Depth 8

```



### Add an investigation note (optional)



Only add a note when there is a genuine investigation observation to record.



```powershell

$noteBody = @{

    body = "Describe the evidence or investigation observation."

} | ConvertTo-Json



Invoke-RestMethod `
    -Uri "$baseUrl/api/reviews/$predictionId/notes" `
    -Method Post `
    -Headers @{ Origin = "http://localhost:8080" } `
    -ContentType "application/json" `
    -Body $noteBody `
    -WebSession $analystSession

```



Notes must contain non-whitespace text and cannot exceed 5,000 characters.



### Record an analyst decision (only after investigation)



This operation writes a decision to the audit history. Do not execute it merely to test the endpoint. Record a decision only when an authorized analyst has independently reached that conclusion.



Allowed values:



- `CONFIRMED_FRAUD`

- `FALSE_POSITIVE`



Example request structure:



```powershell

$decisionBody = @{

    review_status = "FALSE_POSITIVE"

} | ConvertTo-Json



Invoke-RestMethod `
    -Uri "$baseUrl/api/reviews/$predictionId/decision" `
    -Method Post `
    -Headers @{ Origin = "http://localhost:8080" } `
    -ContentType "application/json" `
    -Body $decisionBody `
    -WebSession $analystSession

```



Replace the example decision only with the analyst's actual conclusion. Each successful decision creates an audit-history record associated with the analyst. `APPROVE` predictions cannot enter this workflow.

## 10. Automated tests



Run the worker/root tests from the repository root:



```powershell

python -m pytest .\\tests -q

```



Run Core API tests from the Core API directory:



```powershell

Push-Location .\\core-api



try {

       python -m pytest .\\tests -q

}

finally {

       Pop-Location

}

```



Run inference-service tests from the repository root:



```powershell

python -m pytest .\\inference-service\\tests -q

```



Latest local verification (16 Dec 2026):

| Test suite | Passed |
|---|---:|
| Root/worker | 58 |
| Core API | 364 |
| Inference service | 53 |
| **Total** | **475** |

The Core API suite was run with a newly created disposable PostgreSQL database whose name contained `test`; the database was dropped after the run. All 475 tests passed. The runs emitted deprecation warnings from the installed Starlette/FastAPI stack; these did not fail the tests.



Database-backed Core API tests require a disposable test database configured through `TEST_DATABASE_URL`. The fixture refuses to drop tables unless the database name contains `test`. Never point this variable at the demonstration or production database.



## 11. Database integrity checks



Check the current migration:



```powershell

docker compose exec core-api alembic current

```



Inspect transaction and prediction reconciliation:



```powershell

docker compose exec -T postgres psql `

       -U fraud_user -d fraud_db -c "

SELECT

       t.source,

       COUNT(*) AS transactions,

       COUNT(p.id) AS predictions,

       COUNT(*) FILTER (

           WHERE p.id IS NULL

       ) AS missing_predictions

FROM transactions t

LEFT JOIN fraud_predictions p

       ON p.transaction_id = t.transaction_id

GROUP BY t.source

ORDER BY t.source;

"

```



Interpret missing predictions by source. Customer-submitted transactions may correctly remain `NOT_SCORED`; they should not be treated as failed batch or replay processing.



## 12. Troubleshooting



### Core API is unhealthy



```powershell

docker compose logs --tail 100 core-api

docker compose logs --tail 100 postgres

```



Verify database health and migration status.



### Inference service is unhealthy



```powershell

docker compose logs --tail 100 inference-service

```



Verify that the model artifact is available and that the configured model path is correct.



### PaySim consumer cannot reach inference



```powershell

docker compose logs --tail 150 worker-paysim-consumer

docker compose logs --tail 100 inference-service

```



Check the internal service URL and network connectivity. A successful health GET does not, by itself, prove that the prediction POST succeeds.



### Messages remain pending



```powershell

docker compose exec -T redis redis-cli XPENDING `

       fraud:paysim:transactions paysim-fraud-v1



docker compose exec -T redis redis-cli XPENDING `

       transactions.nepse nepse-anomaly-v1

```



Inspect worker logs before attempting recovery. Do not delete Redis streams or processed markers as a troubleshooting shortcut.



### CSV upload is rejected



Check:



- Authentication and session cookie.

- Fraud analyst or administrator role (plus an allowed `Origin` header on authenticated `POST` calls).

- `.csv` file extension.

- Exact required column names.

- Absence of fraud-label columns.

- File size below the Nginx limit.

- Row count within the API limit.



## 13. Shutdown



Stop running services:



```powershell

docker compose down

```



This stops the containers while retaining the named PostgreSQL volume.



Do not use `docker compose down -v` for normal shutdown: that command removes named volumes and can delete persisted database data.



## 14. Demonstration limitations and responsible use



- PaySim is a synthetic financial transaction dataset, not a Nepalese bank production dataset.

- NEPSE demo events come from a synthetic fixture.

- The NEPSE detector uses rolling statistical and rule-based methods, not the PaySim XGBoost model.

- Batch CSV processing is not a real-time ingestion mechanism.

- Model predictions are risk assessments, not proof of fraud.

- The platform is a decision-support prototype and requires human review.

- No production throughput, sub-millisecond latency, or service-level guarantee is claimed.

- The model's evaluation results should be interpreted within the dataset, split strategy, feature schema, and limitations documented in the project evaluation report.



---



**End of demo runbook.**
