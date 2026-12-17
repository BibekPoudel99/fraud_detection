# Project Context — Paste This Into a New Chat

*Purpose: give a fresh conversation everything it needs to continue this project without re-explaining background. Paste this file's contents (or upload it alongside README.md and data_loader.py) at the start of a new chat.*

*Last updated: 16 Dec 2026 — backend/UI implementation status reconciled, 475 tests passed locally, model replay evaluation and Flow A latency/Redis measurements recorded, and NEPSE explicitly placed on hold.*

---

## Who / what / where

Bibek, a BIT (Bachelor of Information Technology) student at **Himalayan Whitehouse International College** (affiliated with **Purbanchal University**), Kathmandu, Nepal. Final-year capstone: **Apprentice Project (BIT453CO)**, **Track B — AI/ML Integrated Application**.

## Proposal and implementation status

- **Title: LOCKED** — "Real-Time Financial Transaction Monitoring and Fraud Risk Assessment: An Integrated Decision-Support Platform for Nepal's Digital Payment Ecosystem"
- **Proposal: DEFENDED** with the supervisor.
- **Backend framework confirmed with supervisor: FastAPI only — no Flask.** The spec allows deviation from its listed technologies with supervisor approval; this has been obtained explicitly.
- **Architecture: LOCKED** (see README.md Section 5 — "Locked Architecture Decisions," written in ADR style with rationale, for reuse in the viva).

**The proposal and architecture decisions are complete; the implementation is in final verification.** The README is the source of truth for project scope and architecture. For current implementation and remaining acceptance checks, read the status snapshot below and `docs/TASKS.md`; do not follow older dated notes as current instructions.

**Current implementation snapshot (16 Dec 2026):** 58 root/worker tests, 364 Core API tests (run against a temporary disposable PostgreSQL database), and 53 inference-service tests passed. Compose configuration, the deployed Alembic head `24b71bd6d6e3`, and Core API/inference health checks passed on this machine. The previously recorded replay-pool evaluation and paced latency/Redis priming results are in `docs/results/replay_evaluation_xgb-0001.md` and `docs/flow_a_latency_run.md`. At audit time the PaySim consumer container was stopped, so the stack was healthy but no replay was actively running.

**Still required before calling the project complete:** the full browser UI quality/accessibility pass; a teammate's clean-clone and end-to-end run; final report/viva preparation and team commit-history review. NEPSE/Flow B is on hold at the project owner's direction and is excluded from current completion checks.

## Deliverables that exist right now (attach/reference these)

1. **`README.md`** — the authoritative project scope, architecture, current implementation status, evaluation results, and remaining verification items.
2. **`data_loader.py`** — standalone, working Python utility implementing Parquet caching for the PaySim CSV (reads CSV once, caches as Parquet, loads from cache on subsequent runs). Syntax-verified. Ready to drop into the repo as-is; imported via `from data_loader import load_paysim`.
3. **`project-comparison-verified.md`** — historical document from the domain-selection stage (Fraud Detection vs. Agriculture). Superseded by README.md for anything it contradicts; useful only for the reasoning trail behind why fraud detection was chosen.
4. **`docs/API_CONTRACT.md`** — the implemented `/predict` and internal prediction-persistence contracts. It is not a full catalog of browser-facing Core API routes; those are described by the live OpenAPI schema and router code.
5. **`docs/FEATURE_SPEC.md`** — column-by-column feature spec, 12 features (schema 1.0.0, frozen; four origin-side chain features dropped after gate G2 in 0.2.0), FIU-Nepal red-flag mapping (only one of five partly representable), the single shared feature function (`compute_features` / `update_dest_state`), state and priming rules, seven EDA gates with pre-registered decision rules, rule baselines R1–R3. Schema **frozen at `1.0.0`** (12 features; label-only promotion after the real-data run S1-09 passed gates F1 to F8 twice with identical features SHA-256 `5f102f58...ea9`, parity max abs difference exactly 0.0). Any later change to feature names, a formula, `window_steps` or `ratio_clip` bumps the version. Gate results G1 to G7 in section 9, S1-09 results in section 6.2.
6. **`docs/SPRINT1_ISSUES.md`** — historical ready-to-paste issue cards. Its current implementation snapshot supersedes older dated notes; unchecked boxes are issue templates, not a live task board.
7. **Shared code bundle** (`shared/schemas/predict.py`, `shared/features/`, `tools/mock_inference.py`, `tests/`) — implemented; 58 root/worker tests passed in this audit.
8. **`core-api/`** — implemented APIs and app foundation. All 364 Core API tests passed against a temporary disposable PostgreSQL database in this audit. A clean-clone run on a second machine remains open.
9. **`handover/MEMBER_B_BACKEND_BRIEF.md` and `handover/MEMBER_C_FRONTEND_BRIEF.md`** — historical implementation briefs. Current code and tests, not these handover notes, define route behavior; `app.bootstrap` registers the deployed model metadata.
10. **`inference-service/`** (S1-18) — FastAPI service: `POST /predict`, `GET /health`, `X-Internal-Token` check, loads the `xgb-0001` artifact from the read-only `/srv/models` mount. 53 tests passed in this audit; a teammate build check remains open.
11. **`models/`** (gitignored, never committed) — `lr-0001`, `rf-0001`, `xgb-0001` artifacts from S1-11. Share `xgb-0001.joblib` (about 6 KB) with teammates privately; without it their `inference-service` starts but reports unhealthy (503 `MODEL_NOT_LOADED`), which is expected.

## Literature — verification status (all confirmed real, do not re-litigate)

| Source | Status |
|---|---|
| FIU-Nepal (2024), *Cyber Enabled Fraud Strategic Analysis Report* | ✅ Verified |
| Shakya (2018), MSc thesis, UNLV | ✅ Verified |
| Pant et al. (2026), Islington Journal of Multidisciplinary Research | ✅ Verified via direct link |
| Gautam (2026), Kathmandu University student paper | ✅ Verified — full PDF read. NOT peer-reviewed; cite as architectural precedent, not performance authority |
| Timalsina et al. (2026), IJST 3(1) | ✅ Verified — small/new journal, supporting evidence only |
| Hajek, Abedin & Sivarajah — XGBoost mobile-payment framework | ✅ Standard precedent |
| BIS Project Hertha | ✅ Standard precedent |

**Process note:** small Nepal journals (IJMR, IJST) and student ResearchGate uploads don't surface reliably via general search — don't re-flag sources as fabricated on search-silence alone if Bibek has supplied a direct link/PDF; verify from what he provides first.

## Datasets — final, confirmed, do not re-litigate

- **PaySim** — https://www.kaggle.com/datasets/ealaxi/paysim1 — the only labeled dataset; carries 100% of supervised training/evaluation. 6,362,620 txns, 8,213 fraud (~0.13%). Fraud label only ever appears on `TRANSFER`/`CASH_OUT` — detection scope is narrowly **account-takeover, transfer-then-cash-out fraud**, not fraud in general. Synthetic, non-Nepalese.
- **NEPSE Floorsheet** — previously considered for a separate statistical anomaly layer, but Flow B is now on hold at the project owner's direction. Do not start it or raise the source decision until the owner resumes NEPSE work. It has no fraud labels and is separate from the PaySim classifier.
- **Ruled out:** Kaggle "Bank and Financial Institutions Dataset of Nepal" — confirmed to be an NRB branch/institution directory, not transaction data.

## Architecture — fully locked, do not re-litigate unless Bibek reopens it

All below are final decisions with rationale documented in README.md Section 5:

- **One framework (FastAPI), two services:** `core-api` (auth, RBAC, CRUD, dashboards, uploads, orchestration) and `inference-service` (loads model once, exposes `/predict` only) — communicating over internal HTTP. This satisfies spec Section 5.4's "server-side endpoint/service the web app calls."
- **Auth: server-side sessions**, not JWT — an opaque random session-ID cookie with all session data in Redis (same Redis used for streaming), `passlib[bcrypt]` for hashing with a compatible `bcrypt` pin. Starlette's built-in `SessionMiddleware` is deliberately **not** used: its docs describe signed cookie-based sessions (data lives in the client's cookie), which cannot be revoked server-side. The store is `starsessions` (Redis) or an equivalent small custom middleware. Chosen because the spec's wording ("session regeneration, timeout, logout") describes session semantics literally. *(Mechanism corrected 2 Nov 2026; the decision itself is unchanged.)*
- **Presentation:** Jinja2-rendered HTML + vanilla JS (Fetch API) + native FastAPI WebSocket for live dashboard push. No separate SPA/React frontend — deliberately, to avoid unnecessary build complexity for a 3-person team.
- **ORM:** SQLAlchemy 2.0 async + `asyncpg`, migrations via Alembic.
- **Validation:** Pydantic v2 schemas reused across three entry points — API requests, CSV upload rows, and stream events — so validation logic is provably identical everywhere.
- **Streaming workers run as separate long-lived processes** (own Docker Compose services), NOT FastAPI `BackgroundTasks` — this is a correctness decision (background tasks are request-lifecycle-bound, unsuitable for indefinite stream consumption), not a style choice.
- **Three data flows, kept explicitly separate everywhere** (diagrams, objectives, evaluation — never conflate these in writing or in the viva):
  - **Flow A** — PaySim replay pool → Redis Streams → feature engineering (chronological order, no leakage) → `inference-service` → decision → logged → analyst review. **Graded, evaluated core.**
  - **Flow B** — NEPSE floorsheet → a separate statistical/rule-based anomaly path (not the PaySim model). Its code exists, but the project owner has put it on hold; do not describe it as a current live-data demo.
  - **Flow C** — Manual CSV upload → batch scoring via the same trained model as Flow A. **Explicitly NOT part of the real-time claim** — satisfies the spec's compulsory file-upload requirement.
- **PaySim four-way split:** Train (~70%) / Validation (~10–15%) / Test (~10%, source of all reported metrics) / **Replay pool** (~5%, dedicated, held-out, feeds Flow A — kept separate from Test so live-demo numbers and formally-reported numbers come from disjoint data; both pipelines compute features with the same shared function, and primed replay features equal the batch features exactly — `docs/FEATURE_SPEC.md` D6).
- **Chronological replay is mandatory:** replay pool streams in original PaySim `step` order; rolling features computed only from state seen so far in the stream — never precomputed in batch ahead of time (would silently leak future information into a "real-time" feature).
- **Models:** Logistic Regression (baseline, `class_weight='balanced'`) vs. Random Forest (`class_weight='balanced'` or SMOTE on train split only) vs. XGBoost (`scale_pos_weight`) — full rationale and comparison table structure already in README Section 8. **Plus rule baselines R1–R3** as extra comparison rows (R1 = PaySim's own `isFlaggedFraud` rule; R2 = account drained; R3 = drained and amount above 200,000, a figure borrowed from R1, not tuned) — defined in `docs/FEATURE_SPEC.md` section 6.1 and fixed before the test split is read.
- **Scope gate:** only `TRANSFER` and `CASH_OUT` transactions are scored; other types are not sent to `/predict`. Metrics state their denominator (all rows vs. scoped rows).
- **"Real-time" framing — locked, precise language for the report:** *"The prototype performs near-real-time transaction monitoring by ingesting individual transaction events through a streaming layer and producing a fraud-risk decision during the transaction-processing workflow, with end-to-end decision latency measured empirically on the deployed system."* Never claim production throughput, sub-millisecond latency, or uptime SLAs.
- **Detection scope — locked, precise language:** fraud transactions of type TRANSFER and CASH_OUT as labelled by PaySim, which simulates account-takeover fund-draining; the two legs are not linked at the account level in the dataset (EDA gate G2), so the features do not model the chain — not fraud detection in general. (Reworded 5 Nov 2026, approved by Bibek.) NEPSE side is "illustrative market-activity anomaly flagging," never called "fraud detection."
- **Claim wording — locked 2 Nov 2026:** the platform is demonstrated on PaySim's TRANSFER and CASH_OUT fraud labels using synthetic data. Results show the pipeline works; they are not evidence about fraud in Nepali mobile-banking or wallet traffic. Applicability to Nepali traffic needs a real Nepali dataset and a model trained on it (future work, README 11.1 item 6).
- **Title decision already made and closed:** "Real-Time..." kept over "Smart..." — "smart" was rejected as a content-free word inviting an unanswerable viva question; "real-time" is earned and defensible given the architecture above. Do not revisit unless Bibek raises it again.

## Local development utility — built

`data_loader.py` (Section 6 of README, also a standalone file) — reads the PaySim CSV once, writes a local Parquet cache, loads from Parquet on every subsequent run. Development-speed convenience only; explicitly not part of the real-time architecture or model results. **Run successfully against the real CSV:** shape (6362620, 11), dtypes int64 / category / float64 / str / int8.

## Future-work / production path — already drafted (README Section 11.2)

Includes: the verified NRB Regulatory Sandbox pathway (guidelines effective 14 May 2026, real and current, allows licensed institutions/fintechs to pilot AI/ML products under supervision); the push-vs-pull ingestion shift (bank's core banking system pushes events to us vs. our current pull-based replay/poll); synchronous in-line scoring as a distinct future phase with a different latency budget than "near-real-time monitoring"; infrastructure hardening (Kafka/Redpanda cluster, feature store, horizontally scaled inference); schema adaptation to ISO 20022/8583; compliance (STR/SAR reporting format, KYC/AML, data localization); MLOps (model registry, drift detection, canary deployment); SHAP/LIME explainability; active-learning feedback loop from analyst overrides; security hardening (no direct internet exposure, federated IAM, secrets management); scale validation at real bank transaction volumes including seasonal peaks.

## Ruled out / not chosen (closed decisions, don't revisit)

- **Agriculture Yield Forecasting for Nepal** — strong runner-up, grounded in a verified NRB Economic Review paper (Dhakal & Dhungana, 2025). Documented as fallback in `project-comparison-verified.md` only.
- **Credit Risk & Loan Decisioning**, **Open Banking/Financial Intelligence Platform** — evaluated and deprioritized early.
- **Kaggle "Bank and Financial Institutions Dataset of Nepal"** — confirmed not transaction data.
- **Flask** — ruled out once supervisor confirmed FastAPI-only is acceptable.
- **JWT auth, separate SPA frontend, single-service (merged) architecture, FastAPI BackgroundTasks for streaming** — all considered and explicitly rejected in favor of the locked decisions above, with reasoning recorded in README Section 5.

## Progress tracker — current status (16 Dec 2026)

**Implemented and locally verified:**
- Project scope, proposal, architecture, feature schema `1.0.0`, training/test evaluation, and PaySim replay-pool evaluation.
- Core API CRUD, auth/RBAC, review, reports/exports, model logs, upload, WebSocket, and primary Jinja2 pages.
- Docker Compose wiring, model mount, database migration, Redis-backed priming, PaySim producer/consumer, and inference service.
- 475 automated tests passed in this audit: 58 root/worker, 364 Core API (using a newly created disposable PostgreSQL test database, dropped after the run), and 53 inference-service tests.
- Compose configuration, Core API and inference health checks, and Alembic revision `24b71bd6d6e3` passed on this machine.
- Replay-pool evaluation and paced Flow A latency/Redis priming results are recorded in `docs/results/replay_evaluation_xgb-0001.md` and `docs/flow_a_latency_run.md`.

**Remaining before project completion:**
1. Finish the S2-C8 browser quality pass: 360 px and 1280 px layouts, keyboard/accessibility, disclaimer coverage, console errors, and requested screenshots.
2. Complete S2-T1: a teammate runs a clean clone, builds the services, applies migrations/seed/priming, and verifies the active PaySim and CSV flows end to end. At audit time the PaySim consumer was stopped; a replay was not running.
3. Complete S2-T2: final APA report sections, per-member viva notes, and commit-history/attribution review.
4. NEPSE/Flow B remains intentionally on hold and is not included in this completion checklist.

See `docs/TASKS.md`, `docs/SPRINT1_ISSUES.md`, `docs/SPRINT2_ISSUES.md`, and `docs/DEMO_RUNBOOK.md` for current status and verification steps. Older dated entries in the issue cards are historical snapshots, not current instructions.

## Team and ownership (see `docs/TASKS.md` for the full split and Sprint 1)

- **Bibek — lead.** Owns ML (training, evaluation), the ETL pipeline, `inference-service`, workers, and infrastructure (Docker, compose, nginx). Assigns tasks to the other two as GitHub Issues.
- **Member B — backend and security.** Schema owner, auth/sessions, RBAC and access-control tests, Users CRUD, audit-log service, internal predictions endpoint (cards S1-07, S1-10, S1-12, S1-13, S1-17). The skeleton and models were built by Bibek as the foundation PR.
- **Member C — features and frontend.** Jinja2 layout and CSS, login and registration pages, customer pages, Notes and Watchlist CRUD (cards S1-03, S1-08, S1-14, S1-15, S1-16), later dashboards, WebSocket view, CSV upload UI, export.
- No fixed dates yet; work started from the day this was written.

## Locked CRUD / list decisions (README 5.13, 5.14)

- **User delete is hybrid:** hard delete for accounts with no activity; soft delete (`deleted_at`, login disabled, record retained, UI says so) for accounts with activity.
- **Search/filter** on the user list, notes list, watchlist and prediction log.
- **Pagination** on those same four lists.
- **Customer role has no CRUD entity.**
- `fraud_predictions`, `audit_logs`, `model_versions` and `etl_runs` stay append-only by design.
- **Self-registration creates Customer accounts only** (default assumed in the Sprint 1 cards; Admin and Analyst accounts are created by an Admin).

## Decisions settled 5 Dec 2026 (closed unless Bibek reopens)

- **D-1:** Customer-submitted transactions are stored (`source='customer_submit'`) and shown "Not scored yet"; no scoring in Sprint 1 (stateful features need recipient history only the replay worker has; revisit after Flow A runs).
- **D-2:** `audit_logs.review_status` in `PENDING`, `CONFIRMED_FRAUD`, `FALSE_POSITIVE` (constant + DB CHECK).
- **D-3:** `shared/` importable via repo root on `PYTHONPATH` (local and Docker).
- **D-4:** `watchlist.status` in `ACTIVE`, `UNDER_REVIEW`, `CLEARED` (constant + DB CHECK).
- **D-5:** Workers do not write to PostgreSQL; they post decisions to `core-api` `POST /internal/predictions` (token-protected, server-set `decision_written_at`, idempotent). `docs/API_CONTRACT.md` section 14.
- **D-6:** `inference-service` has `GET /health` and checks `X-Internal-Token`.

## Decisions settled 7 and 9 Dec 2026 (S1-11; full text in `docs/SPRINT1_ISSUES.md`)

D-7 imbalance handling; D-8 2 x 2 ablation; D-9 selection metric and small fixed grids; D-10 tier thresholds from validation; D-11 test read once, with a frozen choices file; D-12 XGBoost refit with `best_iteration + 1` trees; D-13 single-level threshold rule; D-14 model artifacts in `models/`.

## Decisions settled 13 and 15 Dec 2026 (S1-18 and the Flow A plan; full text and rationale in `docs/SPRINT1_ISSUES.md`)

D-15 deployed model is the setting `MODEL_ARTIFACT_PATH`, default `xgb-0001`; D-16 token on `/predict` only, `/health` open; D-17 plain `def` handler and one uvicorn worker; D-18 the image installs `xgboost-cpu==3.2.0`; D-19 own 422 handler that does not echo the input. D-20 the replay producer emits all 321,870 replay-pool rows and the consumer skips unscored types; D-21 labels never enter the live path (events and labels are written to separate files, the producer mounts only the events file); D-22 the registration script and the priming ETL live in `core-api/scripts/` and write straight to Postgres; D-23 `model_versions.metrics` = `{"validation": ..., "test": ...}`.

## NEPSE / Flow B — on hold

- **Current decision:** the project owner has put NEPSE work on hold. Do not raise the data-source decision or start Flow B until the owner resumes it.
- **Historical context:** the hosted API (`nepseapi.surajrimal.dev`) previously returned Cloudflare 522 on `/health`, `/Summary` and `/Floorsheet`; the official site (nepalstock.com) was suggested as an alternative, but scraping it was not tested.
- **Options:** (1) self-host `basic-bgnr/NepseUnofficialApi`, timeboxed to 2–3 days; (2) replay historical floorsheets (e.g. `suyogdahal/nepse-data`) as a stand-in feed; (3) retry the hosted API.
- **Consequence:** Flow B is excluded from current completion checks. Revisit the source options only if NEPSE work is resumed.

## Working style / preferences established in this project

- Bibek wants **every factual/citation claim independently verified**, not taken on faith — including claims from other AI assistants or earlier drafts. Report verification failures as "unconfirmed," not "fabricated," unless there's strong positive evidence of fabrication — two Nepal-specific papers were nearly wrongly dropped before direct links confirmed them as genuine.
- Prefers **precise, defensible claims over impressive-sounding ones** — e.g., "near-real-time, measured empirically" rather than "real-time" unqualified; narrow, accurate detection-scope language rather than "fraud detection" unqualified.
- Comfortable with genuine technical ambition (event-driven streaming architecture, multi-service FastAPI setup) as long as it's honestly scoped, buildable by a student team, and every design choice has a stated rationale — treat architecture decisions as things to be defended in a viva, not just implemented.
- Once a decision is locked (title, framework, architecture), treat it as closed unless Bibek explicitly reopens it — don't re-litigate settled choices in new chats.
