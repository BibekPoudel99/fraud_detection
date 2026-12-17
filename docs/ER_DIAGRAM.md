# ER_DIAGRAM.md â€” core-api database (S1-05)

Source of truth is `core-api/app/models/`. This diagram must match the first Alembic migration; when a migration changes a table, change this file in the same PR. Sessions are **not** in the database (they live in Redis).

```mermaid
erDiagram
    roles ||--o{ users : "role_id"
    users ||--o{ transactions : "owner_user_id (nullable)"
    users ||--o{ investigation_notes : "author_user_id"
    users ||--o{ watchlist : "added_by_user_id"
    users ||--o{ audit_logs : "actor_user_id"
    transactions ||--o{ fraud_predictions : "transaction_id"
    transactions ||--o{ investigation_notes : "transaction_id"
    model_versions ||--o{ fraud_predictions : "model_version"
    fraud_predictions ||--o{ audit_logs : "prediction_id"

    roles {
        int id PK
        string name UK "admin | fraud_analyst | customer"
        string description
    }
    users {
        int id PK
        string email UK "stored lower-case (CHECK)"
        string password_hash
        int role_id FK
        bool is_active
        timestamptz deleted_at "soft delete"
        timestamptz created_at
        timestamptz updated_at
    }
    transactions {
        string transaction_id PK "1-64 chars, API_CONTRACT"
        int step
        string type "5 PaySim types (CHECK)"
        double amount
        string name_orig
        double oldbalance_org
        double newbalance_orig
        string name_dest
        double oldbalance_dest
        double newbalance_dest
        string source "replay | batch_upload | customer_submit"
        int owner_user_id FK "nullable"
        timestamptz created_at
    }
    model_versions {
        string version PK
        string algorithm
        jsonb hyperparameters
        jsonb library_versions
        string feature_schema_version
        double threshold_review
        double threshold_high_risk
        jsonb metrics
        string artifact_path
        timestamptz created_at
    }
    fraud_predictions {
        bigint id PK
        string transaction_id FK
        string model_version FK "UNIQUE with transaction_id"
        double fraud_probability
        string risk_tier "APPROVE | REVIEW | HIGH_RISK"
        double threshold_review
        double threshold_high_risk
        jsonb features
        double inference_ms
        timestamptz event_ingested_at
        timestamptz decision_written_at
    }
    audit_logs {
        bigint id PK
        bigint prediction_id FK
        int actor_user_id FK
        string review_status "only updatable column; CHECK PENDING, CONFIRMED_FRAUD, FALSE_POSITIVE"
        timestamptz created_at
    }
    etl_runs {
        bigint id PK
        string kind
        string feature_schema_version
        string status
        timestamptz started_at
        timestamptz finished_at
        jsonb details
        timestamptz created_at
    }
    investigation_notes {
        int id PK
        string transaction_id FK
        int author_user_id FK
        text body
        timestamptz created_at
        timestamptz updated_at
    }
    watchlist {
        int id PK
        string account
        string status
        text reason
        int added_by_user_id FK
        timestamptz created_at
        timestamptz updated_at
    }
```

## Design choices (viva-ready)

| Choice | Why | Alternative rejected |
|---|---|---|
| No label column in `transactions` | The live database cannot hold `isFraud`, so the label cannot leak into the live path. Evaluation labels stay in the offline notebooks. | Storing the label "for later analysis". |
| Money columns are `double precision`, not `NUMERIC` | The feature function computes on Python floats and parity is tested to exactly `0.0`; `NUMERIC` would return `Decimal`s and break exact equality. | `NUMERIC(18,2)`: right for a real ledger, wrong for this reproducibility claim. |
| `(transaction_id, model_version)` unique | Retries and redeliveries insert the same row twice; the second must be a no-op (API_CONTRACT section 8). | Application-level "check then insert" (a race). |
| `features` JSONB stored with each prediction | Any prediction can be explained later from the exact vector that was scored. | Recomputing features at review time (state has moved on). |
| Two timestamps on `fraud_predictions` | `decision_written_at - event_ingested_at` is the measured latency behind the "near-real-time" claim. | A single `created_at`. |
| Database triggers enforce append-only behavior on `fraud_predictions`, `model_versions`, and `etl_runs` (UPDATE/DELETE rejected); `audit_logs` rejects DELETE and permits UPDATE of `review_status` only | Row-level database enforcement supplements application-level append-only behavior. TRUNCATE and privileged owners/superusers who disable or drop triggers are not covered. | Relying on application convention only. |
| `users.email` has a lower-case CHECK | Login lookup and the unique constraint cannot disagree about case. | Case-insensitive collation or a functional index (more moving parts). |
| Soft delete via `deleted_at`; hard delete only when no row references the user | Foreign keys from `transactions`, notes, watchlist and `audit_logs` would otherwise break or erase the trail (README 5.13). | Blanket hard delete. |

## Open items

- Resolved 5 Dec 2026: `audit_logs.review_status` is `PENDING` / `CONFIRMED_FRAUD` / `FALSE_POSITIVE` (D-2); `watchlist.status` is `ACTIVE` / `UNDER_REVIEW` / `CLEARED` (D-4). Both have CHECK constraints built from `app/constants.py`.
- Prediction tables are written only through `POST /internal/predictions` (D-5, card S1-17).
- `etl_runs` columns are a proposal (the README names the table, not its columns).
