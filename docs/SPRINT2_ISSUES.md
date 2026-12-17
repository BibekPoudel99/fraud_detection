# SPRINT2_ISSUES.md — Sprint 2 acceptance cards and remaining validation

Same format as SPRINT1_ISSUES.md. Paste from the `###` title to the next `---`.
Replace `S2-xx` in "Depends on" with real `#numbers` after creating the issues.
All new routes must be added to the table-driven access test (S1-10): a route missing from that table fails the build.
Roles follow README 5.10. Schema changes go in their own small PR with an Alembic migration (CONTRIBUTING).
Every screen that shows a prediction includes `partials/disclaimer.html` (README 5.17).

## Current implementation snapshot (16 Dec 2026)

The cards below are retained as acceptance-criteria templates; unchecked boxes do not mean the features are absent. Automated Core API tests passed 364/364 against a disposable PostgreSQL database, and the relevant UI/page code is present. Items that still require separate evidence are identified here:

| Cards | Current status |
|---|---|
| S2-B1 to B7, B9, B10 | Implemented; covered across the Core API, access-control, WebSocket, and append-only tests. The security checklist is in `docs/SECURITY_CHECKLIST.md`. |
| S2-C1 to C6 | Pages are implemented. The dashboard's exact `?mock=1` mode uses a browser-only development feed; do not treat it as model output or persisted data. |
| S2-B8, S2-C7 | NEPSE routes/pages and worker code exist, but the project owner has put Flow B on hold. Do not start or claim completion of NEPSE work now. |
| S2-C8 | Not signed off: complete the 360 px/1280 px, keyboard/accessibility, all-pages disclaimer, console-error, and screenshot checklist. |
| S2-T1 | Pending: teammate clean-clone and all-flow run. NEPSE is excluded while on hold. |
| S2-T2 | Pending: final report sections, per-member viva notes, and commit-history check. |

This snapshot distinguishes implementation and automated coverage from manual acceptance and team evidence; it does not mark the latter complete.

## Interface contract (agree in the first PR comment, then keep stable)

| Piece | Proposal |
|---|---|
| Prediction log | `GET /api/predictions?date_from&date_to&risk_tier&transaction_id&account&source&review_status&page&page_size` |
| Dashboard summary | `GET /api/dashboard/summary?date_from&date_to` |
| Report | `GET /api/reports/summary?date_from&date_to` |
| Export | `GET /api/exports/predictions.csv` and `.xlsx`, same filters as the log |
| Model logs | `GET /api/models`, `GET /api/models/{version}`, `GET /api/etl-runs` |
| NEPSE | `GET /api/nepse/activity?...` |
| WebSocket | `WS /ws/predictions` (session cookie). Message: `{"type":"prediction","id":1,"transaction_id":"paysim:6040750","risk_tier":"HIGH_RISK","fraud_probability":0.97,"model_version":"xgb-0001","source":"replay","decision_written_at":"<ISO UTC>"}`. No features, no account names. |
| Pages | `/analyst/predictions` (log), `/analyst/review`, `/dashboard`, `/upload`, `/reports`, `/models`, `/market-activity` |
| List response | `{"items":[...],"total":n,"page":1,"page_size":25}`; `page_size` capped at 100 |

---

## Backend (Member B)

### S2-B1 Prediction log API: search, filter, pagination

**Assignee:** Member B  **Labels:** `core-api`, `db`  **Branch:** `core-api/prediction-log-api`

**Goal:** a read-only, filtered, paginated listing of `fraud_predictions` joined with `transactions` for Analysts and Admins (README 5.14).

**Acceptance criteria**
- [ ] `GET /api/predictions` with filters: date range on `decision_written_at`, `risk_tier`, `transaction_id` (exact or prefix), `account` (matches `name_orig` or `name_dest`), `source`, `review_status` (latest audit row, `PENDING` when none).
- [ ] Newest first; `page`/`page_size` validated, `page_size` max 100; response has `total`.
- [ ] List items hold id, transaction_id, type, amount, risk_tier, fraud_probability, model_version, source, timestamps, review_status. The `features` JSON is **not** in the list.
- [ ] Admin and Analyst only: anonymous 401, Customer 403.
- [ ] Filters are parameterised (no string-built SQL); invalid dates or tiers give 422.
- [ ] Index migration (`risk_tier`, `decision_written_at`) in its own PR; the log of the list for 100k rows answers in under a second on your machine (note the measured time in the PR).
- [ ] Added to the access-control table.

**Files likely touched:** `core-api/app/routers/predictions.py`, `schemas/`, `core-api/alembic/versions/`, `core-api/tests/test_predictions_api.py`.

**Depends on:** S1-17.

**How to test:** `python -m pytest core-api\tests\test_predictions_api.py`; seed 50 predictions of mixed tiers through `POST /internal/predictions`, then check each filter, the page boundaries (page 1, last page, beyond the last), and 403 for a customer session.

---

### S2-B2 Review workflow gaps (check what exists first)

**Assignee:** Member B  **Labels:** `core-api`  **Branch:** `core-api/review-completion`

**Goal:** finish the analyst review API that B already started under `/api/reviews`, without rewriting it.

**Acceptance criteria**
- [ ] Tick what already exists and say so in the PR: queue, detail, notes list/add, decision.
- [ ] Queue filters: `review_status`, `risk_tier`, date range; pagination as in B1.
- [ ] Detail returns the decision history (actor, status, time from `audit_logs`), the model version, probability, both thresholds, and the disclaimer text.
- [ ] A decision on an `APPROVE` prediction is rejected (422); each decision inserts an audit row and never updates an old one (only `review_status` is updatable by design, README 5.13).
- [ ] Analyst decisions are attributed to the session user; Customer 403.
- [ ] Tests cover the decision history order and the rejection.

**Files likely touched:** `core-api/app/routers/reviews.py`, `core-api/tests/test_reviews.py`.

**Depends on:** S1-13, S1-17.

**How to test:** `python -m pytest core-api\tests\test_reviews.py`; manual: record two decisions on one prediction and read the history.

---

### S2-B3 WebSocket push after a prediction is committed

**Assignee:** Member B  **Labels:** `core-api`  **Branch:** `core-api/websocket-push`

**Goal:** `WS /ws/predictions` pushes each new prediction to connected Analyst and Admin browsers (README 5.3, 5.18).

**Acceptance criteria**
- [ ] The socket accepts only a valid session cookie of an Admin or Analyst; otherwise it closes (code 1008) before sending anything.
- [ ] After `POST /internal/predictions` **commits** a new row (HTTP 201, not the idempotent 200), the message from the interface contract is broadcast; a failed commit sends nothing.
- [ ] A dead or slow client is dropped without blocking the endpoint; the internal endpoint's response time does not depend on the number of clients.
- [ ] The message holds no features and no account names.
- [ ] Single-process connection manager is fine for this project; write in the PR that several uvicorn workers would need Redis pub/sub (viva answer).
- [ ] Tests: unauthorised close, Customer rejected, one message per created row, none for a duplicate POST.

**Files likely touched:** `core-api/app/ws.py`, `routers/internal_predictions.py`, `main.py`, `core-api/tests/test_ws.py`.

**Depends on:** S1-17, S1-10.

**How to test:** `python -m pytest core-api\tests\test_ws.py`; manual: connect from the browser console as an analyst, `POST /internal/predictions` with the token, see the message.

---

### S2-B4 Flow C (CSV batch upload): align and complete (check what exists first)

**Assignee:** Member B  **Labels:** `core-api`  **Branch:** `core-api/batch-upload-completion`

**Goal:** `POST /api/batch-uploads` matches README 5.10 and gives the UI what it needs.

**Acceptance criteria**
- [ ] **Roles: Admin and Fraud Analyst allowed, Customer 403, anonymous 401** (README 5.10 and Flow C). The runbook currently says the opposite; fix the route and update `docs/DEMO_RUNBOOK.md` in the same PR.
- [ ] Limits as documented (`.csv`, exact nine columns, no label columns, 25 MB, 50,000 rows); the response lists rejected rows as `[{"row": n, "error": "..."}]`, capped at 100, with the total count.
- [ ] Features come from empty state, rows sorted by `step` (stable); chunks of at most 500 go to `/predict` (D7, API_CONTRACT section 8). A test uses more than 500 rows.
- [ ] Transactions are stored with `source = 'batch_upload'`; transaction ids cannot collide with replay ids (use a distinct prefix such as `batch-<upload>-<row>`).
- [ ] Summary response: total, scored, skipped, rejected, model version, tier counts.
- [ ] Tests: wrong roles, missing column, label column, bad number, 501-row file, inference-service down (clean error, nothing half-written).

**Files likely touched:** `core-api/app/routers/batch_uploads.py`, `core-api/tests/test_batch_uploads.py`, `docs/DEMO_RUNBOOK.md`.

**Depends on:** S1-17, model registered (`python -m app.bootstrap`).

**How to test:** `python -m pytest core-api\tests\test_batch_uploads.py`; manual: upload the 5-row demo CSV as analyst (200) and as customer (403).

---

### S2-B5 Dashboard summary and report API (including measured latency)

**Assignee:** Member B  **Labels:** `core-api`  **Branch:** `core-api/summary-report`

**Goal:** the numbers behind the dashboard and the printable report (README 5.14), including the latency that backs the near-real-time claim.

**Acceptance criteria**
- [ ] `GET /api/dashboard/summary`: prediction counts per tier, share flagged, counts per source, review status counts, last 24 h trend by hour (or per `step` bucket if the range is a replay), for the selected date range.
- [ ] `GET /api/reports/summary`: the above plus model snapshot (version, thresholds, validation and test metrics from `model_versions`).
- [ ] **Latency block** for `source = 'replay'` rows: count, median, p95 and max of `decision_written_at - event_ingested_at` (SQL `percentile_cont`), plus median and p95 of `inference_ms`. The response carries a `note`: latency is only meaningful when the replay rate is below the consumer's capacity.
- [ ] Admin and Analyst only; the access table is updated.
- [ ] Every figure comes from one SQL query per block (no loops over rows); empty range returns zeros, not errors.
- [ ] Tests with seeded rows and known timestamps (expected median computed by hand).

**Files likely touched:** `core-api/app/routers/reports.py`, `services/reporting.py`, `core-api/tests/test_reports.py`.

**Depends on:** S1-17.

**How to test:** `python -m pytest core-api\tests\test_reports.py`; manual: after a Flow A run compare the p95 with the consumer log.

---

### S2-B6 Export (CSV and Excel)

**Assignee:** Member B  **Labels:** `core-api`  **Branch:** `core-api/export`

**Goal:** a filtered export of the prediction log (README 5.14).

**Acceptance criteria**
- [ ] `GET /api/exports/predictions.csv` and `.xlsx` accept the same filters as B1; Admin and Analyst only.
- [ ] CSV is streamed (no full load into memory); a hard row cap (for example 100,000) with a clear 422 message above it.
- [ ] No feature JSON and no password or session data in the file; header row fixed and documented.
- [ ] CSV injection guarded: a cell starting with `=`, `+`, `-` or `@` is prefixed with `'`.
- [ ] `openpyxl` pinned in the requirements; `Content-Disposition` gives a dated file name.
- [ ] Tests: header, row count equals the filtered `total`, the injection case, Customer 403.

**Files likely touched:** `core-api/app/routers/exports.py`, `requirements-core-api.txt`, `core-api/tests/test_exports.py`.

**Depends on:** S2-B1.

**How to test:** `python -m pytest core-api\tests\test_exports.py`; open the `.xlsx` in Excel.

---

### S2-B7 Model logs API

**Assignee:** Member B  **Labels:** `core-api`  **Branch:** `core-api/model-logs`

**Goal:** read-only access to model versions and ETL runs (permission matrix: "view model logs": Admin and Analyst).

**Acceptance criteria**
- [ ] `GET /api/models` and `GET /api/models/{version}`: algorithm, hyperparameters, library versions, feature schema version, thresholds, metrics, artifact path, created time, prediction count per tier for that version.
- [ ] `GET /api/etl-runs` (paginated): kind, status, started, finished, details. Shows the `replay_priming` row written by the priming ETL.
- [ ] Read-only: no POST, PUT or DELETE route exists (a test asserts 405).
- [ ] Admin and Analyst only; access table updated.

**Files likely touched:** `core-api/app/routers/models_log.py`, `core-api/tests/test_models_log.py`.

**Depends on:** S1-17.

**How to test:** `python -m pytest core-api\tests\test_models_log.py`; manual: `GET /api/models/xgb-0001` shows the thresholds from `API_CONTRACT.md` section 2.

---

### S2-B8 NEPSE market-activity read API

**Assignee:** Member B  **Labels:** `core-api`  **Branch:** `core-api/nepse-read-api`

**Goal:** read what the NEPSE consumer stored, for the Market Activity panel. The data are synthetic fixture events until the data-source decision is made; every response says so.

**Acceptance criteria**
- [ ] `GET /api/nepse/activity` with filters (symbol, flag type, date range) and pagination; `GET /api/nepse/summary` (counts per flag).
- [ ] Each item carries `data_origin` (for example `synthetic_demo`); no field or message uses "fraud" or "manipulation" (wording rule: "market-activity anomaly flag").
- [ ] Admin and Analyst only (README 5.10).
- [ ] Tests with the fixture rows from `workers/fixtures/nepse_floorsheet_sample.json`.

**Files likely touched:** `core-api/app/routers/nepse.py`, `core-api/tests/test_nepse_api.py`.

**Depends on:** B's NEPSE persistence (already in `main`).

**How to test:** `python -m pytest core-api\tests\test_nepse_api.py`; run the NEPSE producer, then call the endpoint.

---

### S2-B9 (stretch) Append-only enforcement in the database

**Assignee:** Member B  **Labels:** `db`  **Branch:** `db/append-only-triggers`

**Goal:** turn the "append-only by design" claim into a database fact (README 5.13; `core-api/alembic/append_only_triggers.sql` exists).

**Acceptance criteria**
- [ ] A migration applies the triggers for `fraud_predictions`, `model_versions`, `etl_runs`, and for `audit_logs` (only `review_status` updatable, no delete).
- [ ] A test proves UPDATE and DELETE are rejected by the database, not by application code.
- [ ] `alembic downgrade` removes them; the PR states what triggers do not cover (TRUNCATE, superuser), as ER_DIAGRAM.md says.
- [ ] The consumer, batch upload and review flows still pass their tests.

**Files likely touched:** `core-api/alembic/versions/`, `core-api/alembic/append_only_triggers.sql`, `core-api/tests/test_append_only.py`, `docs/ER_DIAGRAM.md`.

**Depends on:** none (merge after the other schema PRs).

**How to test:** `python -m pytest core-api\tests\test_append_only.py`; manual: `UPDATE fraud_predictions SET risk_tier='APPROVE'` in psql must fail.

---

### S2-B10 Final access-control and security pass

**Assignee:** Member B  **Labels:** `core-api`  **Branch:** `core-api/security-final`

**Goal:** close the spec's access-control and session checks across every route added in Sprint 2.

**Acceptance criteria**
- [ ] The table-driven test lists every route of every router (including the WebSocket) against anonymous, customer, analyst and admin; the test fails if a route is missing.
- [ ] CSRF check (SameSite plus token or Origin check) covers every new state-changing route (notes, decisions, upload).
- [ ] Session regeneration, timeout and logout re-tested on the final build; the result is pasted in the PR.
- [ ] No secret in the repo history (`git log -p` search for the token and password patterns); `.env.example` has placeholders only.
- [ ] Responses to the browser never contain `features` of another customer's transaction.
- [ ] A one-page checklist `docs/SECURITY_CHECKLIST.md` (what is enforced, where, which test proves it) for the report and viva.

**Files likely touched:** `core-api/tests/test_access_control.py`, `docs/SECURITY_CHECKLIST.md`.

**Depends on:** S2-B1 to S2-B8.

**How to test:** `python -m pytest core-api\tests\test_access_control.py -v`; manual: log in as Customer and open each analyst URL (expect 403).

---

## Frontend (Member C)

### S2-C1 Prediction log page

**Assignee:** Member C  **Labels:** `frontend`  **Branch:** `frontend/prediction-log`

**Goal:** the Analyst and Admin list of predictions with search, filters and pagination (README 5.14).

**Acceptance criteria**
- [ ] `/analyst/predictions` extends `base.html`, includes the disclaimer, and loads data with `fetch` from `GET /api/predictions` (mock JSON until B1 merges).
- [ ] Filter form: date range, tier, transaction ID, account, source, review status; the URL query string keeps the state, so a filtered view can be reloaded.
- [ ] Pagination controls (first, previous, next, last, page size), correct at page 1 and the last page.
- [ ] Tier shown as text plus colour (not colour alone); probability displayed as "model score", not "chance of fraud".
- [ ] Empty, loading and error states are visible; works at 360 px (table scrolls inside its own container).
- [ ] No data is inserted with `innerHTML` unescaped (use `textContent`).

**Files likely touched:** `core-api/app/templates/predictions.html`, `static/js/predictions.js`, `static/css/`.

**Depends on:** S1-03, S1-08; B1 (mock until merged).

**How to test:** run against the mock, then the real endpoint; screenshots at 360 px and 1280 px; try `<script>` as a transaction ID filter.

---

### S2-C2 Analyst review screens

**Assignee:** Member C  **Labels:** `frontend`  **Branch:** `frontend/review-ui`

**Goal:** the human-review step of Flow A in the browser.

**Acceptance criteria**
- [ ] `/analyst/review`: queue of REVIEW and HIGH_RISK predictions with filters (status, tier, date) and pagination, from `/api/reviews`.
- [ ] Detail view: transaction fields, model version, score, both thresholds, tier, decision history, notes (list, add; edit and delete of own notes through the Notes UI from S1-15).
- [ ] Decision buttons `CONFIRMED_FRAUD` and `FALSE_POSITIVE` with a confirm step in the page (no `alert`/`confirm` dialogs); the UI updates without a reload and shows the new history row.
- [ ] "Add account to watchlist" opens the Watchlist form (S1-16) with the account pre-filled.
- [ ] The text "a model assessment is not proof of fraud" and the disclaimer are visible on the detail view.
- [ ] Hidden or disabled buttons are not the security (B enforces roles); the page handles 403 and 401 by showing a message or redirecting to login.

**Files likely touched:** `templates/review_queue.html`, `review_detail.html`, `static/js/review.js`.

**Depends on:** S1-15, S1-16, S2-B2.

**How to test:** mock first; then record a decision as analyst and check the history; log in as customer and open the page (expect the 403 message).

---

### S2-C3 Live dashboard (WebSocket)

**Assignee:** Member C  **Labels:** `frontend`  **Branch:** `frontend/live-dashboard`

**Goal:** a page that shows predictions as they arrive (README 5.3).

**Acceptance criteria**
- [ ] `/dashboard` connects to `WS /ws/predictions`; shows connection state (connected, reconnecting, closed) and reconnects with a growing delay.
- [ ] Tier counters (since the page opened and from `GET /api/dashboard/summary`), and a table of the latest 50 predictions with new rows highlighted briefly.
- [ ] HIGH_RISK rows link to the review detail.
- [ ] Messages are validated before use (unknown fields ignored, missing fields skipped); text inserted with `textContent`.
- [ ] Works with the dev feed: a small `static/js/dev_feed.js` (loaded only when `?mock=1`) emits fake messages, so the page can be built before B3 merges.
- [ ] Disclaimer banner visible; usable at 360 px.

**Files likely touched:** `templates/dashboard.html`, `static/js/dashboard.js`, `static/js/dev_feed.js`.

**Depends on:** S1-08; S2-B3 and S2-B5 (mock until merged).

**How to test:** `?mock=1`; then with the real socket: start the Flow A consumer (Bibek) or `POST /internal/predictions` by hand and watch the rows appear; stop core-api and watch the reconnect.

---

### S2-C4 CSV upload page (Flow C)

**Assignee:** Member C  **Labels:** `frontend`  **Branch:** `frontend/csv-upload`

**Goal:** the compulsory file-upload feature, with client-side checks and a readable result.

**Acceptance criteria**
- [ ] `/upload` (Admin and Analyst): file picker, `.csv` and size check (20 MB, the Nginx limit) before sending, header check of the nine required columns in the browser (read the first line only), a clear message if a label column is present.
- [ ] Sends `multipart/form-data` with `fetch`; shows progress or a busy state; handles 401, 403, 413, 422, 503 with readable messages.
- [ ] Result view: total, scored, skipped, rejected rows (first 100 with row number and reason), tier counts, model version, the disclaimer; a note that batch upload is **not** part of the real-time claim.
- [ ] A downloadable sample CSV link (5 rows, generated from the runbook script) so an examiner can test quickly.
- [ ] Customer sees no upload link in the nav and gets the 403 message on the URL.

**Files likely touched:** `templates/upload.html`, `static/js/upload.js`, `static/sample_batch.csv`.

**Depends on:** S1-08; S2-B4 (mock until merged).

**How to test:** upload an empty file, a wrong-header file, a label-column file, a valid file; screenshots of each result.

---

### S2-C5 Admin report page and export buttons

**Assignee:** Member C  **Labels:** `frontend`  **Branch:** `frontend/report-export`

**Goal:** the Admin dashboard summary, printable report and export (README 5.14).

**Acceptance criteria**
- [ ] `/reports`: date-range form, tier counts, flagged share, per-source counts, review status counts, the model snapshot, and the latency block (median, p95) with its note, from `/api/reports/summary`.
- [ ] Charts drawn with plain SVG or canvas from the JSON (no build tool); a table version of each chart for accessibility.
- [ ] Export buttons (CSV, Excel) pass the current filters to `/api/exports/...`; download starts without leaving the page.
- [ ] Print stylesheet: the page prints cleanly (no nav, disclaimer kept, page breaks between blocks); "Print" uses the browser print dialog.
- [ ] Wording: "model risk assessment", never "fraud rate" without saying it is the model's flagged share on synthetic data; the page shows the data-origin note.

**Files likely touched:** `templates/reports.html`, `static/js/reports.js`, `static/css/print.css`.

**Depends on:** S2-B5, S2-B6 (mock until merged).

**How to test:** pick a range with no data (zeros, no errors); export both formats and open them; print preview as PDF.

---

### S2-C6 Model logs page

**Assignee:** Member C  **Labels:** `frontend`  **Branch:** `frontend/model-logs`

**Goal:** Admin and Analyst can see which model made each decision.

**Acceptance criteria**
- [ ] `/models`: table of versions (algorithm, feature schema, thresholds, created) and a detail view with hyperparameters, library versions and validation versus test metrics side by side, labelled "test metrics are for reporting, not selection".
- [ ] ETL runs table (kind, status, times, key details such as primed accounts and Redis memory).
- [ ] The synthetic-data and "not a Nepal result" notice is visible on this page.
- [ ] Read-only: no edit controls.

**Files likely touched:** `templates/models.html`, `static/js/models.js`.

**Depends on:** S2-B7.

**How to test:** compare the thresholds on screen with `docs/API_CONTRACT.md` section 2.

---

### S2-C7 NEPSE Market Activity panel

**Assignee:** Member C  **Labels:** `frontend`  **Branch:** `frontend/market-activity`

**Goal:** the separate market-activity panel (Flow B), clearly distinct from fraud scoring.

**Acceptance criteria**
- [ ] `/market-activity` (Admin and Analyst): list and summary from `/api/nepse/activity`, filters and pagination.
- [ ] A permanent banner: "Synthetic demonstration data (or the confirmed source, once chosen). Statistical anomaly flags, not confirmed market manipulation or fraud."
- [ ] The word "fraud" is not used on this page for NEPSE items.
- [ ] If the NEPSE data-source decision changes the source, only the banner text and data-origin label change.

**Files likely touched:** `templates/market_activity.html`, `static/js/market_activity.js`.

**Depends on:** S2-B8. This card is on hold with Flow B; do not start it until NEPSE work is explicitly resumed.

**How to test:** run the NEPSE producer and check the rows and the banner at 360 px.

---

### S2-C8 UI quality pass (responsive, accessibility, disclaimer audit)

**Assignee:** Member C  **Labels:** `frontend`  **Branch:** `frontend/ui-final`

**Goal:** the spec's presentation requirements checked once on the finished application.

**Acceptance criteria**
- [ ] Every page checked at 360 px and 1280 px: no horizontal page scroll, nav collapses, tables scroll in their own container.
- [ ] Every page with a prediction has the disclaimer (a test or script lists templates that render predictions and fails if the partial is missing).
- [ ] Keyboard-only walk-through of login, log, review, upload; visible focus; every input has a label; errors are announced (`aria-live`).
- [ ] Role-based nav matches the permission matrix; a table in the PR shows nav items per role.
- [ ] Screenshots (login, log, review, dashboard, upload, report, models, market activity) saved in `docs/screenshots/` for the report.
- [ ] No inline secrets, no console errors on any page.

**Files likely touched:** `templates/`, `static/css/`, `docs/screenshots/`.

**Depends on:** S2-C1 to S2-C7.

**How to test:** the checklist above; one person other than C repeats the keyboard walk-through.

---

## Team

### S2-T1 Clean-clone run and runbook sync

**Assignee:** all three (Bibek leads)  **Labels:** `infra`, `docs`  **Branch:** `docs/runbook-final`

**Goal:** the project starts from a clean clone on a second machine, and `docs/DEMO_RUNBOOK.md` says what really happens.

**Acceptance criteria**
- [ ] A teammate clones fresh, copies `.env.example`, runs `docker compose up --build -d`, migrates, bootstraps, seeds, and reaches `/health` (also closes the second-machine items of S1-04 and S1-18).
- [ ] The runbook's PaySim section matches Compose (replay file path, event limit and rate, the priming step before the consumer).
- [ ] The three demo flows (A, B, C) each run once from the runbook by someone other than its author.
- [ ] Known limits (synthetic data, no production claims) are in the runbook's last section.

**Files likely touched:** `docs/DEMO_RUNBOOK.md`, `CONTRIBUTING.md`.

**Depends on:** Flow A cards (Bibek), S2-B4.

**How to test:** time the clean-clone run and write the time in the PR.

---

### S2-T2 Report sections and viva notes

**Assignee:** each person writes their own part  **Labels:** `docs`  **Branch:** `docs/report-<name>`

**Goal:** every member can explain and defend what they built; the report parts exist before the deadline.

**Acceptance criteria**
- [ ] Each person writes one page for their area: design choices with the rejected alternative, what is tested and how, known limits (Bibek: ML, ETL, streaming, latency; B: schema, auth, access control, audit; C: UI, validation, accessibility).
- [ ] Each person lists five likely viva questions with a two-sentence answer and the file or test that proves it.
- [ ] Commit history shows each person's own commits (spec 3.8).
- [ ] The claim wording from README section 10 is used unchanged.

**Files likely touched:** `docs/report/`.

**Depends on:** the cards above, for your own area.

**How to test:** another member reads your page and asks one question per paragraph.