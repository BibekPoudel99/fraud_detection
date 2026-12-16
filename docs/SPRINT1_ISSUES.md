# SPRINT1_ISSUES.md — ready-to-paste GitHub issue cards

Each card below is one GitHub issue. Copy everything from its `###` title down to the next `---`. Title goes in the issue title; the rest goes in the body. Set the assignee and labels shown, then link the branch in the PR.

**Card IDs.** `S1-xx` is a placeholder. After you create the issues, replace each `S1-xx` in "Depends on" with the real `#number` GitHub gives it.

**Paths.** I wrote paths as `core-api/app/...`, `notebooks/...` etc. from README and TASKS. If your scaffold names differ, adjust the paths, not the content.

**Commands** are PowerShell (Windows). On macOS/Linux use `curl` instead of `Invoke-RestMethod` and `source .venv/bin/activate`.

## Assumptions baked into the cards (change them before pasting if you disagree)

1. **Registration:** self-registration creates a **Customer** account only. Analyst and Admin accounts are created by an Admin through Users CRUD. (README doesn't say; this is the safe default.)
2. **Sessions:** the browser holds only a random session-ID cookie; session data lives in Redis. README 5.2 was corrected to match (Starlette's `SessionMiddleware` keeps its data in a signed cookie, so it is not used).
3. **S1-11 is new.** TASKS.md says Sprint 1 is done when "the baseline model exists with a metrics table", but none of the ten Sprint 1 rows produces it.
4. **No label in the operational database.** The `transactions` table has no `isFraud` column, so the label cannot leak into the live path.

## Order and dependencies

```
S1-00 tooling (all)
S1-01 contracts + shared code (Bibek)       -> unblocks everyone
S1-02 core-api skeleton (B) --> S1-04 Docker/compose (Bibek)
        \--> S1-05 DB models + Alembic (B) --> S1-07 auth (B) --> S1-10 roles + access tests (B)
S1-03 Jinja2 layout (C) --> S1-08 login pages (C)  (mock until S1-07 merges)
S1-06 EDA + split (Bibek) --> S1-09 feature function on real data (Bibek) --> S1-11 baseline models (Bibek)
S1-10 (B) --> S1-12 Users CRUD (B)          S1-13 audit service (B) --> S1-17 internal predictions endpoint (B)
S1-08 (C) --> S1-14 customer pages, S1-15 notes CRUD, S1-16 watchlist CRUD (C)
S1-04 + S1-11 (Bibek) --> S1-18 inference-service (Bibek) --> Flow A cards S1-19 to S1-24 (Bibek, planned 15 Dec 2026)
```

Start in parallel on day one: S1-00, S1-01, S1-02, S1-03, S1-06.

**Status update, 5 Dec 2026.**
- **S1-02 and S1-05 were built by Bibek** as one foundation PR (merged 6 Dec 2026; 17 tests pass on Bibek's machine, first migration `d2cfbf62d434` generated and applied, seed script run) (`core-api/foundation`: app factory, settings, async DB, nine models, Alembic environment, `require_role`, pagination, test fixtures, `docs/ER_DIAGRAM.md`), because they blocked everything else. Member B's first card is S1-07. Not yet run on a second machine.
- **S1-09** is run on the real data (all gates PASS twice, identical features hash) and the schema is **frozen at `1.0.0`** (reported done by Bibek, 6 Dec 2026); only the Redis-store check remains.
- **S1-11** (widened 7 Dec 2026 to three models plus the 2 x 2 ablation): `notebooks/03_baseline_models.ipynb` was run on the real data by Bibek (smoke test, then the full profile on 9 Dec 2026: 12 models, test split read once). Results: `docs/results/baseline_metrics.md`. Closed out 11 Dec 2026 (Bibek reports the commit done): the freeze commit `96ed3a3` (9 Dec, 18:02 +0545) precedes the results; the reproducibility rerun was identical at 1e-6 (it reused the saved fits, so it does not test retraining); the interpretation and the `requirements.txt` pins were added. Model artifacts go to the repository root `models/` (Bibek's choice, 9 Dec 2026), not `data/models/`. Design decisions D-7 to D-14 below.
- **S1-04** (12 Dec 2026): Dockerfile, compose changes, `.dockerignore` and `.env.example` were written (by Claude, applied by Bibek); the compose file passes `docker compose config`; Bibek then ran it: `postgres`, `redis`, `core-api` and `inference-service` report healthy on his machine. Open: a teammate repeats it on a second machine (tracked under S1-18).
- **S1-01** (reported by Bibek): the 33 tests in `tests/` pass on his machine; the reviewer's own run is still open.
- **S1-18** (inference-service): done on Bibek's machine (52 unit tests plus parity tests on the real artifacts; the container and the host give identical scores). Open: a teammate builds it. Decisions D-15 to D-19.
- **Flow A plan (15 Dec 2026):** next work is the registration script, the Redis store and its parity test, the priming ETL, the replay producer, the fraud consumer, and the worker image with the end-to-end run (proposed cards S1-19 to S1-24, not yet written; see `docs/TASKS.md` section 2a). Decisions D-20 to D-23.
- **Issues S1-03, 07, 08, 10, 12 to 17** are being created on GitHub from the briefs (6 Dec 2026); titles are the card ID plus the card name.
- **Cards S1-12 to S1-17** are new. Their full text (goal, criteria, files, dependencies, how to test) is in `handover/MEMBER_B_BACKEND_BRIEF.md` and `handover/MEMBER_C_FRONTEND_BRIEF.md`; the summaries below are for the board.
- **Decisions D-1 to D-6** are settled (see the end of this file); **D-7 to D-12** were added 7 Dec 2026, **D-13, D-14** on 9 Dec 2026, **D-15 to D-19** on 13 Dec 2026 (S1-18) and **D-20 to D-23** on 15 Dec 2026 (Flow A plan).

---

### S1-00 Team tooling and environment checklist

**Assignee:** each of the three (one checklist, three people tick their own)  **Labels:** `infra`, `docs`  **Branch:** none (no code)

**Goal:** all three machines run the same Python minor version and the stack tooling, so "works on my machine" problems don't eat Sprint 1.

**Acceptance criteria**
- [ ] Same Python minor version for all three; the version is written in `.python-version` (or README) in a small PR.
- [ ] Docker Desktop runs; `docker compose version` prints a version.
- [ ] `git config user.name` and `user.email` match your GitHub account (commits are attributed to you).
- [ ] You can clone the repo, create `.venv`, activate it, and `pip install` the pinned `requirements.txt` without errors.
- [ ] `.env` is copied from `.env.example` and is **not** tracked by git (`git status` doesn't list it).
- [ ] The team agrees on `ruff` and `black` (or none); decision noted in CONTRIBUTING.md.

**Files likely touched:** `.python-version`, `CONTRIBUTING.md`.

**Depends on:** none.

**How to test:**
```powershell
python --version
docker compose version
git config user.name; git config user.email
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
git status   # .env must not appear
```
Comment on the issue with the output of the first three lines.

---

### S1-01 Merge the contracts and shared code

**Assignee:** Bibek (reviewer: Member B or C)  **Labels:** `docs`, `ml`  **Branch:** `docs/contracts-and-shared-code`

**Goal:** the `/predict` contract, the feature spec and the shared code land on `main`, so B and C can build against a mock of `inference-service` while the real one doesn't exist yet.

**Acceptance criteria**
- [ ] `docs/API_CONTRACT.md` and `docs/FEATURE_SPEC.md` are on `main`.
- [ ] `shared/schemas/predict.py`, `shared/features/core.py`, `shared/features/batch.py`, `tools/mock_inference.py` and `tests/` are on `main`, with `__init__.py` in `shared/`, `shared/schemas/`, `shared/features/` and `tools/`.
- [ ] `requirements.txt` pins exact versions of what the tests need (`pydantic`, `pandas`, `fastapi`, `uvicorn`, `httpx`, `pytest`).
- [ ] **The reviewer** runs the tests and the mock on their own machine and comments the result.
- [x] `tests/test_mock_inference.py` passes (the 33 tests in `tests/` pass on Bibek's machine; it was not run when the files were written, because FastAPI could not be installed in the sandbox).

**Files likely touched:** `docs/`, `shared/`, `tools/`, `tests/`, `requirements.txt`.

**Depends on:** none.

**How to test:**
```powershell
pip install -r requirements.txt
python -m pytest
$env:PYTHONPATH = "."
uvicorn tools.mock_inference:app --port 8001
# in a second terminal:
$body = '{"feature_schema_version":"1.0.0","instances":[{"transaction_id":"demo-HIGH","features":{"f":1}}]}'
Invoke-RestMethod -Method Post -Uri http://localhost:8001/predict -ContentType "application/json" -Body $body
```
Expect `risk_tier` = `HIGH_RISK` and `model_version` = `mock-0`.

---

### S1-02 core-api skeleton: app factory, settings, async DB session

**Assignee:** ~~Member B~~ Bibek (done as `core-api/foundation`, 5 Dec 2026; Member B reviews)  **Labels:** `core-api`  **Branch:** `core-api/foundation`

**Goal:** a running `core-api` that every other piece can plug into: configuration from `.env`, an async database session, and one health route.

**Acceptance criteria**
- [ ] `create_app()` app factory; run with `uvicorn app.main:create_app --factory`.
- [ ] `Settings` class using `pydantic-settings` reading `.env`: database URL, Redis URL, session secret key, inference-service base URL, session idle timeout. Missing required values stop startup with a clear error naming the variable.
- [ ] `.env.example` lists every variable with a **placeholder** value; `.env` is in `.gitignore`.
- [ ] Async SQLAlchemy engine and a `get_db` dependency yielding an `AsyncSession` (asyncpg driver).
- [ ] `GET /health` returns 200 and checks the database with a trivial query; returns 503 if the database is unreachable.
- [ ] Folder layout for later work exists as empty packages: `routers/`, `models/`, `schemas/`, `services/`, `templates/`, `static/`.
- [ ] No secrets anywhere in the diff.

**Files likely touched:** `core-api/app/main.py`, `config.py`, `db.py`, `deps.py`, `core-api/requirements` (or the root file), `.env.example`.

**Depends on:** none (needs a local Postgres; until S1-04 merges, run one with `docker run`).

**How to test:**
```powershell
docker run --name pg-dev -e POSTGRES_PASSWORD=dev -p 5432:5432 -d postgres:16
# set DATABASE_URL in .env, then:
uvicorn app.main:create_app --factory --port 8000
Invoke-RestMethod http://localhost:8000/health
# remove DATABASE_URL from .env -> startup must fail naming DATABASE_URL
docker stop pg-dev   # /health must now return 503
```

---

### S1-03 Jinja2 base layout, responsive CSS, role navigation, disclaimer banner

**Assignee:** Member C  **Labels:** `frontend`  **Branch:** `frontend/base-layout`

**Goal:** one base template every page extends, so every screen gets the same layout, role-appropriate navigation, and the required decision-support disclaimer.

**Acceptance criteria**
- [ ] `base.html` with header, nav, content block, footer, flash-message area; static CSS and JS mounted at `/static`.
- [ ] Responsive: no horizontal scroll at 360 px or 1280 px wide; nav collapses on narrow screens.
- [ ] Nav items depend on a `current_user.role` value in the template context (Admin, Fraud Analyst, Customer, anonymous). **This is display only; real access control is S1-10.** Add a comment in the template saying so.
- [ ] A reusable `partials/disclaimer.html` with the exact text from README 5.17: *"This is a probability-based decision-support estimate, not a fraud determination. All flagged transactions require human review before action is taken."* Any template that shows a prediction includes it.
- [ ] Works without the database: a small throwaway page (`templates/_preview.html` plus a dev-only route, or a static HTML file) renders the layout with dummy users for each role.
- [ ] Semantic HTML, form labels, visible keyboard focus.

**Files likely touched:** `core-api/app/templates/base.html`, `partials/`, `core-api/app/static/css/`, `static/js/`.

**Depends on:** none (use your own tiny FastAPI stub until S1-02 merges).

**How to test:** render the preview for each of the four dummy roles; check the nav items; use the browser's device toolbar at 360 px and 1280 px; attach one screenshot per width to the PR.

---

### S1-04 Dockerfile(s) and docker-compose running postgres, redis, core-api

**Assignee:** Bibek  **Labels:** `infra`  **Branch:** `infra/compose-core`

**Goal:** `docker compose up --build` starts a working stack on any teammate's machine from a clean clone.

**Acceptance criteria**
- [ ] `core-api/Dockerfile` (slim Python image, non-root user, installs from the pinned requirements).
- [ ] `docker-compose.yml` with `postgres`, `redis`, `core-api`; named volume for Postgres data; healthchecks on `postgres` and `redis`; `core-api` uses `depends_on: condition: service_healthy`.
- [ ] Configuration comes from `.env` (no secrets in the compose file or the images).
- [ ] `core-api` is reachable on the published port and `/health` returns 200.
- [ ] Data survives `docker compose down` and `up` (volume check).
- [ ] CONTRIBUTING.md "Running the stack locally" is updated to match what actually runs (compose v2 syntax: `docker compose`).
- [ ] **A teammate has run it on their own machine** and commented the result.

**Files likely touched:** `core-api/Dockerfile`, `docker-compose.yml`, `.env.example`, `CONTRIBUTING.md`, `.dockerignore`.

**Depends on:** S1-02 (needs an app to build).

**How to test:**
```powershell
git clone <repo> fresh-clone; cd fresh-clone
Copy-Item .env.example .env
docker compose up --build -d
docker compose ps                 # all healthy
Invoke-RestMethod http://localhost:8000/health
docker compose down; docker compose up -d   # data volume still there
```

**Design notes (12 Dec 2026; viva-ready):**
- **Build context is the repository root**, not `core-api/`, because the image must contain `shared/` (D-3: the repo root is on `PYTHONPATH`). With `build: ./core-api` the build could not see `shared/`.
- **`.dockerignore` at the repo root** keeps `.env`, `.venv`, `data/` (the PaySim files), notebooks and git history out of the build context and out of every image ("no secrets in the images").
- **`DATABASE_URL`, `REDIS_URL` and `INFERENCE_SERVICE_URL` are overridden** in the compose `environment:` block, which takes precedence over `env_file`. The values in `.env` say `localhost`, which inside a container is the container itself. The Postgres password is read from `.env` and compose refuses to start without it.
- **Postgres is published on host port 5433** (container 5432), so a Postgres already installed on the host does not clash. Containers use `postgres:5432`.
- **Services without a Dockerfile** (`nginx`, four workers) stay in the file (`inference-service` got its Dockerfile in S1-18 and now starts by default) under `profiles: ["full"]`, so plain `docker compose up` does not try to build them.
- **Migrations are not run automatically at container start.** `docker compose exec core-api alembic upgrade head` is explicit, so a schema change is always a deliberate step.
- **Gotcha:** the Postgres volume keeps the password it was first created with. A new `POSTGRES_PASSWORD` needs `docker compose down -v` (deletes local dev data), or keep the old password.

---

### S1-05 SQLAlchemy 2.0 models, first Alembic migration, ER diagram

**Assignee:** ~~Member B~~ Bibek built the models in `core-api/foundation` (5 Dec 2026). Member B stays schema owner from here: reviews them, generates and reviews the first Alembic migration, and owns every later schema change  **Labels:** `db`, `core-api`  **Branch:** `core-api/foundation` (models), `db/first-migration` (B)

**Goal:** every table the platform needs, as async SQLAlchemy models plus one reviewed Alembic migration, with the append-only tables protected and the ER diagram written down.

**Acceptance criteria**
- [ ] Models exist for: `roles`, `users`, `transactions`, `fraud_predictions`, `model_versions`, `audit_logs`, `etl_runs`, `investigation_notes`, `watchlist`. (Sessions live in Redis, not here.)
- [ ] `users`: unique email, `password_hash`, `role_id`, `is_active`, `deleted_at` (soft delete), timestamps.
- [ ] `transactions`: `transaction_id` (string, primary key, up to 64 chars, matching `docs/API_CONTRACT.md`), `step`, `type`, `amount`, `name_orig`, `oldbalance_org`, `newbalance_orig`, `name_dest`, `oldbalance_dest`, `newbalance_dest`, `source` (`replay` / `batch_upload` / `customer_submit`), nullable owner user. **No `isFraud` / label column.**
- [ ] `fraud_predictions`: foreign keys to `transactions` and `model_versions`; `fraud_probability`, `risk_tier` (`APPROVE` / `REVIEW` / `HIGH_RISK`), the two thresholds used, `features` (JSONB), `inference_ms`, and **two timestamps for the latency measurement**: `event_ingested_at` and `decision_written_at`. **Unique on `(transaction_id, model_version)`.**
- [ ] `model_versions`: version string (primary key), algorithm, hyperparameters (JSONB), library versions (JSONB), `feature_schema_version`, thresholds, metrics (JSONB), artifact path, created timestamp.
- [ ] `audit_logs`: links to a prediction and an actor; `review_status` is the **only** column that may ever be updated.
- [ ] `fraud_predictions`, `audit_logs`, `model_versions`, `etl_runs` have no update or delete code path (`audit_logs.review_status` excepted). Stretch: revoke UPDATE/DELETE from the application DB role, or add triggers, and show it in the PR.
- [ ] `investigation_notes` and `watchlist` match README 5.13 (notes linked to a transaction and an author; watchlist with account, status, reason, who added it).
- [ ] `alembic upgrade head` on an empty database creates everything; `alembic downgrade base` removes it.
- [ ] A dev-only seed script creates the three roles and one user per role; passwords come from the environment, never hard-coded.
- [ ] `docs/ER_DIAGRAM.md` with a Mermaid ER diagram matching the migration.
- [ ] Field names for prediction fields match `docs/API_CONTRACT.md` section 5.

**Files likely touched:** `core-api/app/models/*.py`, `core-api/alembic/`, `core-api/scripts/seed_dev.py`, `docs/ER_DIAGRAM.md`.

**Depends on:** S1-02.

**How to test:**
```powershell
alembic upgrade head
# psql / any client: list tables, check unique (transaction_id, model_version)
alembic downgrade base; alembic upgrade head
python scripts/seed_dev.py
python -m pytest tests/test_models.py   # inserting a duplicate (transaction_id, model_version) must fail
```
The schema is also a shared file: this PR contains **only** models and the migration (CONTRIBUTING.md rule).

---

### S1-06 EDA notebook and four-way chronological split

**Assignee:** Bibek  **Labels:** `ml`, `etl`  **Branch:** `ml/eda-and-split`

**Goal:** answer the seven EDA gates in `docs/FEATURE_SPEC.md` section 7 with real numbers, and cut the PaySim data into train / validation / test / replay pool in chronological order.

**Acceptance criteria**
- [ ] `notebooks/01_eda_and_split.ipynb` runs top to bottom from the Parquet cache.
- [ ] Gates G1 to G7 each have their question, the computed numbers and the decision taken (using the rule written in the spec). **Label-conditioned gates (G2, G7) are computed on the train split only**; the cutoffs in the notebook's first cell are set before the first run and committed.
- [ ] The split is by **row position in the original order** (about 70 / 15 / 10 / 5 percent, README 7.1), each cut snapped to the start of a `step`, with the exact boundary row indexes saved to `docs/split_boundaries.json` (small file, committed).
- [ ] Asserted in the notebook: `step` is non-decreasing across the whole frame; the four ranges are contiguous, ordered and do not overlap; every row belongs to exactly one split.
- [ ] A table of row count, fraud count and fraud rate per split, **both over all rows and over `TRANSFER` + `CASH_OUT` only** (gate G6).
- [ ] The notebook never fits anything on validation, test or replay data.
- [ ] Gate results pasted into `docs/FEATURE_SPEC.md` section 9.

**Files likely touched:** `notebooks/01_eda_and_split.ipynb`, `docs/split_boundaries.json`, `docs/FEATURE_SPEC.md`.

**Depends on:** none (uses `data_loader.py` and the existing Parquet cache).

**How to test:** restart the kernel and run all cells twice; `docs/split_boundaries.json` must be identical both times.

---

### S1-07 Auth: login, logout, Redis-backed server-side sessions, bcrypt

**Assignee:** Member B  **Labels:** `core-api`  **Branch:** `core-api/auth-sessions`

**Goal:** login and logout with real server-side sessions: the cookie is only an opaque ID, the data is in Redis, and the three spec behaviours (regeneration on login, timeout, proper logout) are demonstrably true.

**Acceptance criteria**
- [ ] The session cookie holds **only a random session ID** (`HttpOnly`, `SameSite=Lax`, `Secure` switchable by a setting for HTTPS). Session data (user id, role) is in Redis under that ID with a TTL.
- [ ] **Do not use Starlette's built-in `SessionMiddleware`**: it stores the data in the cookie. Use `starsessions` with its Redis store (it has `regenerate_session_id`), or a small custom middleware. Record the choice and why in the PR description (viva material).
- [ ] **Regeneration:** a new session ID is issued on successful login; the old ID no longer works (test).
- [ ] **Timeout:** idle timeout comes from settings (default documented in `.env.example`); an expired session is rejected (test with a very short timeout).
- [ ] **Logout:** deletes the Redis key and clears the cookie; replaying the old cookie fails (test).
- [ ] Passwords hashed with bcrypt. `passlib 1.7.4` is reported to break with `bcrypt` 4.1 and newer (`AttributeError`/`ValueError`), so pin a compatible version (reports suggest `bcrypt==4.0.1`) or call `bcrypt` directly; **verify with the login test** and record the pin in `requirements.txt`.
- [ ] Wrong password and unknown email give the same generic error. Inactive and soft-deleted users cannot log in.
- [ ] State-changing requests are protected against CSRF (SameSite plus a token or an Origin check); describe the approach in the PR.
- [ ] Self-registration route creates a **Customer** only.
- [ ] `GET /whoami` returns the current user's id and role, or 401 (used by tests and the nav).
- [ ] Tests run against Redis (compose Redis or a fake) and cover every behaviour above.

**Files likely touched:** `core-api/app/routers/auth.py`, `services/auth.py`, `services/sessions.py`, `core-api/tests/test_auth.py`, `requirements.txt`.

**Depends on:** S1-05 (users table).

**How to test:**
```powershell
python -m pytest tests/test_auth.py
# manual: log in, copy the cookie value, log out, then replay the old cookie with
Invoke-RestMethod http://localhost:8000/whoami -Headers @{Cookie="session=<old value>"}   # expect 401
docker compose exec redis redis-cli keys "*"    # the session key exists after login, gone after logout
```

---

### S1-08 Login and registration pages

**Assignee:** Member C  **Labels:** `frontend`  **Branch:** `frontend/login-pages`

**Goal:** login and registration pages that give instant client-side feedback and use an asynchronous (Fetch) request, as the spec's scripting requirements ask.

**Acceptance criteria**
- [ ] `login.html` and `register.html` extend `base.html` (S1-03).
- [ ] Client-side validation before sending: required fields, email format, password rules agreed with B; messages shown next to the field.
- [ ] Form submits with `fetch`; success redirects by role (Admin, Fraud Analyst, Customer landing pages can be placeholders); failures (401, 422, 500) show a readable message without a page reload.
- [ ] Registration creates a Customer only; the page does not offer a role choice.
- [ ] Logout control in the nav.
- [ ] Works at 360 px; labelled inputs; no password shown in URL, console or page source.
- [ ] While S1-07 isn't merged, runs against a mock endpoint; switching to the real one is a one-line change noted in the PR.

**Files likely touched:** `core-api/app/templates/login.html`, `register.html`, `static/js/auth.js`.

**Depends on:** S1-03 (can mock until S1-07 merges).

**How to test:** submit empty, malformed and valid forms; check each error message; run once against the mock and once against the real endpoint after S1-07 merges; attach screenshots at both widths.

---

### S1-09 Run the shared feature function on the real data and freeze the schema

**Assignee:** Bibek  **Labels:** `ml`, `etl`  **Branch:** `ml/features-real-data`

**Goal:** prove on the real PaySim data that training and streaming features are identical, measure the cost, and freeze `feature_schema_version` at `1.0.0`.

**Acceptance criteria**
- [x] Peak memory and run time measured on the full pass (the first-1M figure was unusable because freed memory was reused; documented in `docs/FEATURE_SPEC.md` section 6.2).
- [x] Features for all scored rows are cached as `data/cache/features_v<version>.parquet` (gitignored).
- [x] **Parity on real data** (maximum absolute difference exactly `0.0`, run twice, identical features SHA-256 `5f102f58...ea9`): state primed at the replay-pool boundary for the recipient accounts of the replay pool reproduces the batch features with a maximum absolute difference of exactly `0.0`.
- [ ] The same parity test passes against the **real Redis-backed store** once it exists (until then, against the JSON stand-in). *(Open until the Redis store exists.)*
- [x] Gate G2 failed (5 Nov 2026): features 11 to 14 were dropped; the schema is now `0.2.0` with 12 features, already changed in `FEATURE_SPEC.md` and `shared/features/` together. Priming needs recipient accounts only.
- [x] Gate results filled in (`docs/FEATURE_SPEC.md` 6.2, `docs/results/s1_09_feature_run.json`).
- [x] `FEATURE_SCHEMA_VERSION` set to `1.0.0` (PR `ml/freeze-1.0.0`; the hash had to stay identical). Done, 6 Dec 2026.

**Files likely touched:** `shared/features/`, `docs/FEATURE_SPEC.md`, `notebooks/02_features_and_parity.ipynb`, `tests/`.

**Depends on:** S1-06.

**How to test:** run `python -m pytest`, then the real-data parity cell in `notebooks/02_features_and_parity.ipynb`; the printed maximum difference must be `0.0`.

---

### S1-10 `require_role`, ownership checks and access-control tests

**Assignee:** Member B  **Labels:** `core-api`  **Branch:** `core-api/rbac-and-access-tests`

**Goal:** server-side role enforcement on every protected route, proven by a test that tries each role against each route, so the hand-test an examiner will do (log in as Customer, edit the URL) is already automated.

**Acceptance criteria**
- [ ] `require_role(*roles)` dependency: no session gives 401 (HTML routes redirect to login, JSON routes return 401); wrong role gives 403.
- [ ] Ownership helper: a Customer can read only transactions whose owner is their own user id; another customer's id gives 403 or 404 (pick one, document it).
- [ ] A user deactivated or soft-deleted while logged in is rejected on the next request.
- [ ] Stub protected routes exist so tests have something to hit: `/admin/users`, `/analyst/predictions`, `/customer/transactions` (minimal pages).
- [ ] **Table-driven test:** every route × {anonymous, customer, analyst, admin} with the expected status. The test **fails if any non-public route is missing from the table**, so new routes can't be added unprotected.
- [ ] Permission matrix matches README 5.10.

**Files likely touched:** `core-api/app/deps.py`, `routers/`, `core-api/tests/test_access_control.py`.

**Depends on:** S1-07.

**How to test:**
```powershell
python -m pytest tests/test_access_control.py -v
# manual: log in as Customer, open /admin/users in the browser -> 403
```

---

### S1-11 Baseline models and the metrics table (Logistic Regression, Random Forest, XGBoost + rule baselines)

**Assignee:** Bibek  **Labels:** `ml`  **Branch:** `ml/baseline-models`

**Goal:** the first real results: Logistic Regression (the baseline), Random Forest and XGBoost, and the three rule baselines R1 to R3 on the same test rows, with a 2 x 2 ablation of the two open feature groups and the distribution check of the two stateful features. (Added because TASKS.md says Sprint 1 ends with "a baseline model with a metrics table" but no Sprint 1 row produces it. **Scope widened 7 Dec 2026** from "Logistic Regression + rules" at Bibek's request, so the test split is read once for all models instead of twice.)

**Acceptance criteria**
- [ ] `notebooks/03_baseline_models.ipynb` runs top to bottom first in the `quick` profile (smoke test: 10% of train, validation plays the final split, **no test label is read**, writes only under `data/cache/baseline_quick/`), then in the `full` profile.
- [ ] All three models train on the **train split only**, `random_state` taken from `docs/split_boundaries.json` (42). Imbalance: `class_weight='balanced'` for Logistic Regression and Random Forest, `scale_pos_weight` (legitimate / fraud in train) for XGBoost (D-7). The Logistic Regression scaler is fitted on train only and saved inside the artifact (FEATURE_SPEC D9).
- [ ] Settings and thresholds are chosen on the **validation split only**, from small fixed grids written in the notebook's config cell before the first `full` run; selection metric is validation PR-AUC (`average_precision_score`). XGBoost's tree count comes from early stopping on validation, then the chosen setting is refit with exactly `best_iteration + 1` trees (D-9, D-12).
- [ ] The chosen settings and thresholds are frozen to `docs/results/baseline_frozen_choices.json` and **committed before the test split is read**. The test split is read **once**, in the final-evaluation cell, which raises if the freeze file is missing or changed, or if called twice. The replay pool is never loaded.
- [ ] Integrity checks N0 to N9 pass: schema version equals the pre-registered one; the feature cache equals a fresh pass of `shared/features` on the first 1M rows (exactly); scored-row and fraud counts per split equal `docs/split_boundaries.json`; R1 to R3 on the train split reproduce the counts recorded in `docs/FEATURE_SPEC.md` (R1 TP 3, FP 0, FN 3,630; R2 TP 3,558, FP 818,744; R3 TP 2,309, FP 417,409).
- [ ] Rule baselines R1, R2, R3 exactly as defined in `docs/FEATURE_SPEC.md` section 6.1, on the same test rows. R1 is reported as supplied (16 rows in the whole dataset, so near-zero recall is expected).
- [ ] **Ablation (2 x 2):** every model on four feature sets: `all12`, `no_balance` (minus the 4 balance-consistency features), `no_stateful` (minus the 2 stateful features) and `stateless6` (neither), each with its own validation-chosen setting from the same grid (D-8).
- [ ] Results table: precision, recall, F1, PR-AUC (models only) and confusion matrix at the validation-chosen REVIEW threshold; the HIGH_RISK-threshold table; the tier table; validation-versus-test at the same thresholds; approximate bootstrap intervals for PR-AUC and for the paired differences.
- [ ] Every metric states its denominator (scored rows = `TRANSFER` + `CASH_OUT`, with the all-rows rate alongside) **and the fraud base rate of the split it was computed on** (rates differ strongly between splits, so PR-AUC and precision are not comparable across them).
- [ ] The distribution of `dest_inbound_transfer_count_24h` and `dest_has_prior_inbound_transfer` on the train split is reported (overall, by class, by type); this closes the open item in `docs/FEATURE_SPEC.md` section 10 once the numbers are pasted there.
- [ ] Artifacts for the three `all12` models in `models/` at the repository root (gitignored, D-14): fitted estimator (scaler inside the pipeline), `feature_names` in order, `feature_schema_version`, `model_version` (`lr-0001`, `rf-0001`, `xgb-0001`), the two tier thresholds (D-10), hyperparameters, library versions, `random_state`, **validation metrics only**. Each artifact is reloaded and re-scored by the notebook.
- [ ] `docs/results/baseline_metrics.json` (feeds `model_versions`), `baseline_metrics.md` and the PR-curve PNG are committed; the interpretation section of the Markdown file is written **after** the numbers are read; exact `==` pins for `scikit-learn`, `xgboost`, `joblib`, `pyarrow` go into `requirements.txt`.

**Files likely touched:** `notebooks/03_baseline_models.ipynb`, `docs/results/baseline_frozen_choices.json`, `docs/results/baseline_metrics.json`, `docs/results/baseline_metrics.md`, `docs/results/baseline_pr_curves_test.png`, `requirements.txt`, `.gitignore` (add `models/*` and `!models/.gitkeep` if it is not already ignored), `docs/FEATURE_SPEC.md` (section 10 open item), `shared/` (only if a feature bug is found, via its own PR).

**Depends on:** S1-09.

**How to test:**
```powershell
pip install scikit-learn xgboost pyarrow jupyter ipykernel matplotlib
pip show xgboost scikit-learn pyarrow     # note the versions
# 1. smoke test: leave PROFILE = "quick" in the config cell, run all cells (minutes)
# 2. set PROFILE = "full", restart the kernel, run all cells up to the freeze cell,
#    then: git add docs/results/baseline_frozen_choices.json; git commit
#    then run the rest (final evaluation reads the test split once)
# 3. reproducibility: restart, set OVERWRITE_ARTIFACTS = True, run all again:
#    "reproducibility vs previous run" must say identical at 1e-6 (fits resume from models/_work)
```
A teammate checks that `read_final_split_once(` is called exactly once, that no other cell loads test rows, and that the freeze file is in the commit history before the results files. XGBoost 3.3.0's release notes (17 Jun 2026) raise its minimum Python to 3.12; on Python 3.11.5 pip installed 3.2.0 (Bibek's run, 9 Dec 2026); record the installed version.

**Status (9 Dec 2026, from Bibek's run on his machine).** Done: smoke test; full profile (12 models; test split read once; the three `all12` artifacts saved). Confirmed 11 Dec 2026: the freeze file was committed first (`96ed3a3`, 9 Dec 18:02 +0545; the results were written at 18:05:41); the reproducibility rerun was identical at 1e-6 (it reused the saved fits in `models/_work/`, so it checks evaluation and artifact reload, not retraining); `xgb__no_stateful` is the only model whose recorded rule is `single_level_top`; the interpretation and the `requirements.txt` pins were added. Bibek reports the final commit done; its contents were not shown to me. Headline (test split, base rate 0.00454): PR-AUC on all 12 features is 0.9951 (Logistic Regression), 0.9999 (Random Forest), 1.0000 (XGBoost); the best rule (R3) has F1 0.0287. Ablation: the balance-consistency group matters a lot for Logistic Regression (0.9951 to 0.7690) and little for the tree models; the two stateful features add nothing measurable for any model. Environment: Python 3.11.5, numpy 2.4.6, pandas 3.0.5, scikit-learn 1.9.1, xgboost 3.2.0, joblib 1.6.0, pyarrow 25.0.1. Notes: the notebook writes `artifact_path` with Windows backslashes (normalise to `/` when filling `model_versions`); artifact sizes under 0.05 MB display as 0.0.

---

### S1-12 Users CRUD (Admin)

**Assignee:** Member B  **Labels:** `core-api`  **Branch:** `core-api/users-crud`  **Depends on:** S1-07, S1-10
**Goal:** Admin list, create, edit, deactivate and hybrid delete of users, with search and pagination (README 5.13, 5.14). Full card: `handover/MEMBER_B_BACKEND_BRIEF.md`. Deletes the `/admin/users` stub.

---

### S1-13 Audit-log service (insert-only, one updatable column)

**Assignee:** Member B  **Labels:** `core-api`, `db`  **Branch:** `core-api/audit-service`  **Depends on:** foundation
**Goal:** the only code that writes `audit_logs`: one insert function, one function that updates `review_status` and nothing else, no delete. Values from `REVIEW_STATUSES` (D-2). Full card in the B brief.

---

### S1-14 Customer pages (submit a transaction, see your own)

**Assignee:** Member C  **Labels:** `frontend`, `core-api`  **Branch:** `frontend/customer-pages`  **Depends on:** S1-08, S1-10
**Goal:** a Customer submits a transaction (stored, "Not scored yet", D-1) and sees only their own, ownership enforced on the server. Full card in the C brief.

---

### S1-15 Investigation Notes CRUD

**Assignee:** Member C  **Labels:** `frontend`, `core-api`  **Branch:** `frontend/notes-crud`  **Depends on:** S1-08, S1-10
**Goal:** Analyst own notes, Admin all notes; create, edit, delete, search, pagination. Full card in the C brief.

---

### S1-16 Watchlist (flagged accounts) CRUD

**Assignee:** Member C  **Labels:** `frontend`, `core-api`  **Branch:** `frontend/watchlist-crud`  **Depends on:** S1-08, S1-10
**Goal:** Admin and Analyst manage flagged accounts; status from `WATCHLIST_STATUSES` (D-4); search and pagination. Full card in the C brief.

---

### S1-17 Internal endpoint `POST /internal/predictions`

**Assignee:** Member B  **Labels:** `core-api`  **Branch:** `core-api/internal-predictions`  **Depends on:** S1-13 (start after it merges)
**Goal:** the only door through which Flow A decisions reach the database (D-5): token-protected, writes `transactions` and `fraud_predictions` in one transaction, server-set `decision_written_at`, idempotent on `(transaction_id, model_version)`. Contract in `docs/API_CONTRACT.md` section 14; full card in the B brief.


### S1-18 inference-service: /predict, /health, token check

**Assignee:** Bibek  **Labels:** `ml`, `infra`  **Branch:** `inference-service/predict-endpoint`

**Goal:** a stateless FastAPI service that loads one artifact from `models/` at startup and implements `docs/API_CONTRACT.md` sections 3 to 7 and 13. No database, no Redis.

**Acceptance criteria**
- [x] Artifact checked at load: `feature_names` equal `shared.features.FEATURE_NAMES`, schema version equals `FEATURE_SCHEMA_VERSION`, thresholds valid, a smoke prediction works. A failed check leaves the service up but unhealthy (503 `MODEL_NOT_LOADED`).
- [x] `POST /predict` uses `shared/schemas/predict.py` unchanged. Check order: token 401, validation 422, model 503, schema version 409, per-instance names 409.
- [x] `GET /health` returns 200 once loaded and 503 before; no token needed.
- [x] `X-Internal-Token` compared in constant time against `INTERNAL_API_TOKEN`; `ErrorCode.UNAUTHORIZED` and the 401 row added to the contract in the same PR.
- [x] Own 422 handler (same `detail` shape, no echoed input).
- [x] Dockerfile with repo-root context, no models in the image; compose mounts `./models:/srv/models:ro`, healthcheck, no `env_file`.
- [x] Tests: 52 unit tests with a synthetic artifact; parity with direct `predict_proba` on 1,000 real validation rows per model.
- [ ] **A teammate builds the image and runs `docker compose up` on their machine** (also closes S1-04's second-machine item).

**Files:** `inference-service/` (`inference_app/`, `tests/`, `Dockerfile`, `requirements-inference-service.txt`), `docker-compose.yml`, `shared/schemas/predict.py`, `docs/API_CONTRACT.md`.
**Depends on:** S1-01, S1-04, S1-11.
**How to test:** `$env:PYTHONPATH = ".;inference-service"; python -m pytest inference-service\tests -q -s`, then `docker compose up --build -d` and `docker compose ps`.

---

## Decisions settled on 5 Dec 2026

| # | Decision |
|---|---|
| D-1 | Customer-submitted transactions are stored (`source='customer_submit'`) and shown "Not scored yet"; no scoring in Sprint 1, because the stateful features need recipient history that only the replay worker holds. Revisit once Flow A runs. |
| D-2 | `audit_logs.review_status` in `PENDING`, `CONFIRMED_FRAUD`, `FALSE_POSITIVE` (constant plus DB CHECK). |
| D-3 | `shared/` is importable by putting the repo root on `PYTHONPATH` (locally and in Docker). |
| D-4 | `watchlist.status` in `ACTIVE`, `UNDER_REVIEW`, `CLEARED` (constant plus DB CHECK). |
| D-5 | Workers do not write to PostgreSQL; they post decisions to `core-api` `POST /internal/predictions`. |
| D-6 | `inference-service` has `GET /health` and checks `X-Internal-Token`; `INTERNAL_API_TOKEN` is a required `core-api` setting. |

## Decisions settled on 7 Dec 2026 (S1-11; delegated by Bibek: "do what is best"; reopen any by saying so)

All values below are starting values fixed in the notebook's config cell **before** the first `full` run; a change after that is a new training run (new `model_version`).

| # | Decision | Why (viva-ready) | Alternative rejected |
|---|---|---|---|
| D-7 | Imbalance: `class_weight='balanced'` (Logistic Regression, Random Forest), `scale_pos_weight` = legitimate / fraud in train (XGBoost). (Confirmed by Bibek 6 Dec: "your decision is okay".) | No synthetic rows and no extra dependency; one sentence explains it for all three models. Scores are not calibrated probabilities (API_CONTRACT section 6), which is why ranking and validation-chosen thresholds are used. | SMOTE: a second mechanism to defend, fitted only on train, and it changes the data the model sees. |
| D-8 | **2 x 2 ablation:** every model on `all12`, `no_balance`, `no_stateful`, `stateless6`; each set gets the same grid and its own validation-chosen setting. Only `all12` becomes a deployable artifact. | FEATURE_SPEC requires with/without the balance-consistency group; section 10 asks to include the two stateful features. Removing one group at a time can mislead when two groups carry the same signal; the full factorial separates the cases. A smaller set cannot be deployed unchanged: `/predict` requires exactly the artifact's feature names, so it would be a schema (MAJOR) and contract change. | Three sets (all, minus balance, minus stateful): cannot tell overlap from independence. |
| D-9 | Selection metric = validation PR-AUC (`average_precision_score`); small fixed grids (Logistic Regression `C` in 4 values; Random Forest 3 depth / leaf settings, 200 trees, `max_samples` 0.25; XGBoost `max_depth` x `min_child_weight` = 4, learning rate 0.1, up to 600 rounds, early stopping 30 on validation). | Fraud is 0.1 to 0.5% of scored rows, so accuracy is meaningless; PR-AUC needs no threshold. Validation holds about 570 frauds, so a large search would mostly fit noise. Random Forest is bounded so fit time and artifact size stay manageable. | Wide randomized search; unbounded trees. |
| D-10 | Tier thresholds per model, chosen on validation: `review` = highest score with validation recall >= 0.95; `high_risk` = lowest score above `review` with validation precision >= 0.90 (else the validation-F1-optimal score above `review`, and the fallback is recorded). Each threshold is placed **midway** between the chosen validation score and the next lower distinct one. | Recall does not depend on the base rate (if per-class score distributions hold); precision does, so precision measured on validation reads higher on test and replay (higher base rates); both are reported. Midway placement: Random Forest scores are heavily tied and threaded summation changes their last bit (about 1e-16), which flipped tiers of boundary rows between runs in testing; midway keeps validation flags identical and removes the effect. | Thresholds equal to observed scores (unstable); a fixed 0.5. |
| D-11 | The test split is read once: choices are frozen to `docs/results/baseline_frozen_choices.json` (SHA-256 kept in memory) and committed first; `read_final_split_once()` refuses without it and refuses a second call; the `quick` profile uses validation as its final split and never loads test labels; the replay pool is never loaded. | Makes "evaluated once at the end" a property of the code that a teammate can check by search, not a promise. | Convention only. |
| D-12 | XGBoost: choose `n_estimators` by early stopping on validation, then refit the chosen setting with exactly `best_iteration + 1` trees and no early stopping. | The saved artifact then does not depend on early-stopping prediction behaviour in `inference-service` (the API page for this behaviour was only partly confirmed). | Saving the early-stopped model as is. |

## Decisions settled on 9 Dec 2026 (S1-11, found in the first full run; reopen any by saying so)

| # | Decision | Why (viva-ready) | Alternative rejected |
|---|---|---|---|
| D-13 | If no distinct validation score lies above a model's `review` level (at least 95% of validation frauds share the model's top score), `high_risk` is placed midway between the `review` threshold and that top score, and the rule is recorded as `single_level_top`. | Found with XGBoost `no_stateful` (1 tree, 10 distinct scores, 565 of 570 validation frauds at the top score, precision 1.0 there): D-10 assumed a higher score exists and stopped with an error. Midway placement keeps every validation flag unchanged, satisfies the contract's `review < high_risk`, and does not put a threshold on a tied score. Decided from validation behaviour only, before the freeze file was written; the test split had not been read. The REVIEW tier is then empty for that model. It affects an ablation cell, not a deployable artifact. | Stop with an error (blocks the run); a lower recall target for that one model (a per-model rule); equal thresholds (violates the contract). |
| D-14 | Model artifacts are saved in `models/` at the repository root (gitignored: `models/*`, with `!models/.gitkeep` if the folder is tracked); `models/_work/` holds the resume files. | Bibek's choice (9 Dec 2026; the card had said `data/models/`). A top-level folder is easy to find and to mount into `inference-service` later (the mount itself is decided in S1-04). | `data/models/` (the original card text). |

## Decisions settled on 13 Dec 2026 (S1-18)

| # | Decision | Why (viva-ready) |
|---|---|---|
| D-15 | Deployed model is the setting `MODEL_ARTIFACT_PATH`, default `xgb-0001`. | Validation cannot separate Random Forest and XGBoost (both PR-AUC 1.0, 0 false positives); XGBoost is chosen on size and speed (artifact 5.9 KB against 753 KB). Test split not used for the choice. |
| D-16 | Token required on `/predict` only; `/health` is open. | A Compose healthcheck should not carry the secret; `/health` reveals only up or down. |
| D-17 | Plain `def` handler, one uvicorn worker. | CPU-bound scoring runs in FastAPI's threadpool and does not block `/health`; one copy of the model in memory; Flow A sends one instance per call. |
| D-18 | The image installs `xgboost-cpu==3.2.0`, not `xgboost`. | On Linux, `xgboost` pulls a 337 MB `nvidia-nccl` package a CPU service never uses (132 MB + 337 MB against 5.6 MB for `xgboost-cpu`, measured with `pip download`). Same `xgboost` Python package; container and host gave identical predictions. |
| D-19 | Own 422 handler that does not echo the input. | FastAPI's default handler returned 500 for a body containing NaN (found by test) and echoes request values. |

## Decisions settled on 15 Dec 2026 (Flow A plan, accepted by Bibek; reopen any by saying so)

| # | Decision | Why (viva-ready) |
|---|---|---|
| D-20 | The replay producer emits all 321,870 replay-pool rows; the consumer skips unscored types (still acknowledging them). | Faithful replay in data order; the "skip scoring, still acknowledge" path in FEATURE_SPEC section 5 gets exercised. State is unaffected because only `TRANSFER` changes it. |
| D-21 | Labels never enter the live path: the ETL writes `replay_pool_events.parquet` (no label) and `replay_pool_labels.parquet` separately; the producer container mounts only the events file; evaluation joins offline on the row number in `ps-<row>`. | Makes "the label cannot leak into Flow A" true by construction, matching the label-free `transactions` table. |
| D-22 | The `model_versions` registration script and the priming ETL live in `core-api/scripts/` and write straight to Postgres. | D-5 restricts only `transactions` and `fraud_predictions`; TASKS.md gives the `model_versions` and `etl_runs` writers to Bibek. |
| D-23 | `model_versions.metrics` = `{"validation": <artifact metrics>, "test": <baseline_metrics.json entry>}`. | The test split was read once and frozen; a labelled key stops anyone reading it as a selection metric. |

---

## Sprint 1 is done when

- All three run `docker compose up --build` and reach `/health` (S1-04).
- You can log in as Admin, Analyst and Customer and each sees only their own pages (S1-07, S1-08, S1-10).
- The three CRUD entities work (S1-12, S1-15, S1-16), customers can submit and view their own transactions (S1-14), and the audit service exists (S1-13).
- The baseline model exists with a metrics table (S1-11).

**Your pinned reminder:** the NEPSE data-source decision is still open. It comes up when the Flow A workers run, which is after Sprint 1.
