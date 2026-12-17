# TASKS.md — Ownership, Sprint 1, and Workflow

*Bibek leads. Tasks are handed out as GitHub Issues; nobody starts a piece of work that isn't an issue. No fixed calendar dates yet — work is ordered by dependency, and dates get attached when the sprint board is created.*

*Last updated: 16 Dec 2026 — implementation status reconciled against the current code, tests, Compose stack, and results documents.*

Names below: **Bibek (Lead)**, **Member B**, **Member C** — replace B and C with real names once you decide who is stronger at what.

## Current status (16 Dec 2026)

- Sprint 1 backend, inference, and model work is implemented. The Core API suite passed 364 tests against a temporary disposable PostgreSQL database; the root/worker suite passed 58 and inference-service passed 53.
- Sprint 2 backend APIs and the main UI pages are present. Automated tests passed; the manual UI-quality checklist and a second-machine clean-clone run remain open. See `docs/SPRINT2_ISSUES.md` for card-by-card status.
- Flow A model evaluation and paced latency/Redis priming measurements are recorded in `docs/results/replay_evaluation_xgb-0001.md` and `docs/flow_a_latency_run.md`. At the latest audit the PaySim consumer was stopped; use the runbook to prime before starting it.
- NEPSE/Flow B is on hold at the project owner's direction. Exclude it from the current demo and completion checklist until resumed.
- Step 5 still requires teammate clean-clone verification, final end-to-end checking, report/viva preparation, and the commit-history review.

---

## 1. Ownership split

The split follows the architecture's own seams (see CONTRIBUTING.md), so people rarely edit the same files.

| Owner | Area | What they own |
|---|---|---|
| **Bibek (Lead)** | ML, ETL, infrastructure, and the `core-api` foundation | `notebooks/`, `shared/`, `inference-service/`, `workers/`, Dockerfiles, `docker-compose.yml`, `nginx.conf`, pinned `requirements.txt`, latency logging; the foundation PR (skeleton, models, `require_role`, pagination, test fixtures) |
| **Member B** | Backend and security | schema owner (reviews the foundation models, generates the first Alembic migration, owns later schema changes), auth + sessions, access-control tests, Users CRUD, audit-log service, internal predictions endpoint |
| **Member C** | Features and frontend | Jinja2 layout and CSS, login pages, customer pages, Notes CRUD, Watchlist CRUD, then dashboards, WebSocket live view, CSV upload UI, export |

### Bibek — full list
1. EDA notebook on the PaySim Parquet cache
2. Four-way chronological split (train / val / test / replay pool), fixed `random_state`
3. Feature spec (`docs/FEATURE_SPEC.md`) and the single shared feature function in `shared/`
4. Baseline Logistic Regression, then Random Forest, then XGBoost, with the metrics table (precision, recall, F1, PR-AUC, confusion matrix), plus the rule baselines R1–R3 (`docs/FEATURE_SPEC.md` section 6.1)
5. `docs/API_CONTRACT.md` — `/predict` request/response schema (**first deliverable, unblocks B and C**)
6. `inference-service` (loads the model once, `/predict` only)
7. Workers: PaySim replay producer, PaySim fraud consumer (NEPSE workers later, see section 5)
8. Dockerfiles, compose that actually runs, `nginx.conf`
9. Latency timestamps at ingestion and decision-write
10. `model_versions` and `etl_runs` writers

### Member B — full list
1. `core-api` skeleton: app factory, `pydantic-settings` config, async DB session
2. SQLAlchemy 2.0 models for every table, first Alembic migration, ER diagram in `docs/`
3. Auth: login/logout, bcrypt hashing, Redis-backed server-side sessions (opaque session-ID cookie), session regeneration on login, timeout
4. `require_role(...)` dependency and per-user ownership checks
5. Users CRUD (Admin): create, edit, activate/deactivate, **hybrid delete** (hard delete if no activity, soft delete via `deleted_at` otherwise), with search/filter and pagination
6. Audit-log writer (insert-only; update only on the review-status field)
7. Access-control tests: log in as each role and try other roles' URLs, expecting 403

### Member C — full list
1. Jinja2 base template, responsive CSS, role-based navigation, persistent decision-support disclaimer banner
2. Login/registration pages with client-side validation
3. Customer pages: submit a transaction, view own transactions only
4. Investigation Notes CRUD (Analyst own, Admin all) with search and pagination
5. Watchlist / Flagged Accounts CRUD (Admin and Analyst) with search and pagination
6. Later: prediction log listing with filters, analyst review UI, WebSocket live view, CSV upload UI (Flow C), CSV/Excel export and printable report

**Handover (5 Dec 2026):** B and C each work from one brief file (`handover/MEMBER_B_BACKEND_BRIEF.md`, `handover/MEMBER_C_FRONTEND_BRIEF.md`) pasted into their own Claude chat. The two briefs share an identical interface contract (section 3), so neither waits for the other. Their cards are S1-07, S1-10, S1-12, S1-13, S1-17 (B) and S1-03, S1-08, S1-14, S1-15, S1-16 (C).

**Dependency:** C works against mock data and mock templates until B's models and auth merge. B and C both need `docs/API_CONTRACT.md` before they touch anything that calls `inference-service`.

---

## 2. Sprint 1 — in order

Ready-to-paste issue cards for tasks 1–17 (plus a team tooling checklist) are in `docs/SPRINT1_ISSUES.md`.

| # | Task | Owner | Blocked by |
|---|---|---|---|
| 1 | `docs/API_CONTRACT.md` (`/predict` schema) | Bibek | — |
| 2 | `core-api` skeleton, config, async DB session | Bibek (foundation PR; B reviews) | — |
| 3 | Jinja2 base layout, CSS, nav, disclaimer banner | C | — |
| 4 | Dockerfiles + compose runs `postgres`, `redis`, `core-api` | Bibek | 2 (needs an app to build) |
| 5 | SQLAlchemy models + ER diagram (Bibek, foundation PR); first Alembic migration (B) | Bibek / B | 2 |
| 6 | EDA + four-way split notebook | Bibek | — |
| 7 | Auth: login/logout, sessions, bcrypt | B | 5 |
| 8 | Login pages | C | 3 (can mock until 7 merges) |
| 9 | `docs/FEATURE_SPEC.md` + shared feature function | Bibek | 6 |
| 10 | `require_role` + ownership checks + access tests | B | 7 |
| 11 | Baseline Logistic Regression + rule baselines R1–R3, metrics table | Bibek | 9 |
| 12 | Users CRUD (Admin) | B | 7, 10 |
| 13 | Audit-log service | B | foundation |
| 14 | Customer pages (submit, view own) | C | 8, 10 |
| 15 | Investigation Notes CRUD | C | 8, 10 |
| 16 | Watchlist CRUD | C | 8, 10 |
| 17 | Internal endpoint `POST /internal/predictions` | B | 13 |

Sprint 1 is done when: all three can run `docker compose up`, log in as each role, and see role-appropriate pages; the three CRUD entities work; the baseline model exists with a metrics table (task 11).

---

## 3. How to run it

**Board.** Use GitHub Projects with columns *Backlog / In progress / In review / Done*. Labels by area: `ml`, `etl`, `infra`, `core-api`, `frontend`, `db`, `docs`.

**One issue = one branch = one PR.** Branch naming from CONTRIBUTING.md (`core-api/auth-sessions`). Keep PRs small and merged quickly.

**Task card template** (paste into every issue):

```
Goal:
Acceptance criteria:
- [ ]
- [ ]
Files likely touched:
Depends on (issue #):
How to test:
```

**Review rules.** Branch protection requires one review. A teammate reviews Bibek's PRs too — leading doesn't exempt you, and every member's history counts toward the spec's commit-history requirement (3.8). Each person commits their own work under their own GitHub account.

**Syncs.** A short check-in two or three times a week: what merged, what's blocked, what's next. Bibek assigns the next issue at the end of each one.

**Handing out work.** When you want a task done, write the card, assign it, and label it. Anything vague gets a card before it gets started.

**Tooling checklist (everyone):**
- [ ] Python version pinned (same minor version for all three)
- [ ] Docker Desktop working; `docker-compose up --build` succeeds
- [ ] `.env` copied from `.env.example`
- [ ] `pre-commit` or `ruff` + `black` agreed (optional but cheap)
- [ ] Each person's Git name/email set so commits are attributed correctly

---

## 4. Rules that protect the project

- Nobody pushes to `main`.
- Schema changes only through Alembic migrations, in their own small PR.
- Feature logic is written once in `shared/`; notebooks and workers import it. Never reimplemented.
- Never commit `.env`, raw CSV, Parquet cache or model artifacts.
- Flows A, B and C stay separate in code, docs and the viva.

---

## 5. Pinned open item — NEPSE data source

**Status: on hold at the project owner's direction.** Do not spend time on the data-source decision or start Flow B until the owner resumes NEPSE work. The previous hosted-API failure and options below are retained as historical context.

Options:
1. Self-host `basic-bgnr/NepseUnofficialApi` (timebox 2–3 days; fall back if it fails)
2. Replay historical floorsheets (e.g. `suyogdahal/nepse-data`) as a stand-in for a live feed
3. Retry the hosted API

**Decision checkpoint:** defer until NEPSE work is explicitly resumed. Flow B does not block Flow A or the current completion checks.
