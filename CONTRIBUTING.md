# Working as a 3-Person Team on One Repo

One shared GitHub repo, one Postgres/Redis setup per developer's machine (via `docker compose up`), never a shared live database — everyone runs the full stack locally, and the repo is how code moves between you, not a shared server.

## Initial setup (once)

1. One person creates the GitHub repo (private, under one person's account or a shared GitHub org/team — an org is cleaner for a 3-person group project, easier to manage access without one person "owning" it).
2. That person adds the other two as **collaborators** (Settings → Collaborators), or as team members if using an org.
3. Everyone clones it locally:
   ```bash
   git clone https://github.com/<your-org-or-user>/<repo-name>.git
   cd <repo-name>
   cp .env.example .env   # fill in local values, .env is gitignored — never pushed
   ```
4. Set up branch protection on `main` (Settings → Branches → add rule for `main`): require at least 1 pull-request review before merging, and require the branch to be up to date before merging. This is what actually prevents the classic group-project disaster of one person's untested push breaking everyone else's local setup.

## Branching strategy — keep it simple

- **`main`** — always working. Nobody pushes to `main` directly; it only updates via merged pull requests.
- **One feature branch per unit of work**, named by area and task: `core-api/auth-sessions`, `inference-service/predict-endpoint`, `workers/paysim-consumer`, `ml/xgboost-training`. Since your architecture already splits cleanly into `core-api` / `inference-service` / `workers` / `notebooks`, this naming convention also roughly maps to "who's likely working on what" without formally assigning it.

```bash
git checkout main
git pull
git checkout -b core-api/auth-sessions
# ... do the work ...
git add .
git commit -m "Add session-based auth with Redis backend"
git push -u origin core-api/auth-sessions
# open a Pull Request on GitHub, ask one of the other two to review, then merge
```

## Why a PR-based flow specifically (not just pushing to main)

Beyond avoiding conflicts, this is also what your spec's Section 3.8 is checking for: "commits must be made regularly and meaningfully throughout the semester" and "a repository containing a single commit made shortly before submission will be treated as evidence of poor development process." A steady stream of small, dated, individually-attributed commits and PRs across the semester is exactly the evidence trail that satisfies this — and it happens naturally if you actually work this way, rather than needing to be manufactured near the deadline.

## Splitting the work along the architecture's own seams

The locked architecture (see README.md Section 5) already divides into independent pieces — use that division for task assignment, since it minimizes how often two people need to touch the same file:

| Area | Roughly independent of | Good for |
|---|---|---|
| `core-api/` (auth, RBAC, CRUD, dashboards) | `inference-service`, `workers` | Whoever's strongest on backend/web |
| `inference-service/` (model loading, `/predict`) | `core-api` (only needs the HTTP contract agreed) | Whoever's doing the model training too — same person naturally owns both |
| `workers/` (4 streaming processes) | `core-api` internals | Whoever wants to focus on the Redis Streams/real-time piece |
| `notebooks/` (data loading, feature engineering, training, evaluation) | everything else until a model artifact is produced | The person driving the ML side |

**Agree on the contract before splitting, not after:** the `inference-service`'s `/predict` request/response schema (exact field names, types) needs to be settled by all three of you *before* `core-api` and `inference-service` are built in parallel — otherwise you'll integrate two pieces that don't fit. Same for the feature-engineering function signature that both the training notebook and the `workers/` consumer need to call identically (this is the same training/serving-consistency point already flagged in README Section 7.1 — write that function once, in a shared module both notebooks and workers import, don't reimplement it twice).

## Avoiding merge conflicts on shared files

- `docker-compose.yml`, `.env.example`, and the SQLAlchemy models directory are the most likely conflict points since everyone eventually touches them. Whoever adds a new service or table, do it in its own small PR, merged quickly, rather than batching it into a bigger feature branch that sits open for days.
- Database schema changes go through Alembic migrations (one migration file per change, committed), not manual `ALTER TABLE` — so schema history is itself part of the Git history, not something only one person's local DB knows about.

## Day-to-day

```bash
# start of a work session
git checkout main && git pull
git checkout -b <your-branch>

# whenever you want to check what's changed on main since you branched
git fetch origin && git log main..HEAD    # what you have that main doesn't
git log HEAD..origin/main                  # what main has that you don't

# keep your branch current if main has moved on while you were working
git checkout main && git pull
git checkout <your-branch>
git merge main    # resolve any conflicts locally, then keep working
```

## Running the stack locally (any of the three of you)

**First time (PowerShell; on macOS/Linux use `cp` and `curl`):**

1. `Copy-Item .env.example .env`, then fill in `POSTGRES_PASSWORD` (letters and digits only, because it is placed inside a URL), `SESSION_SECRET_KEY` and `INTERNAL_API_TOKEN` (the generator command is in the file). Use the same password in the `DATABASE_URL` line.
2. `docker compose up --build -d`
3. `docker compose ps`: `postgres`, `redis`, `core-api` and `inference-service` should show `healthy` (core-api can take up to about 30 seconds). `inference-service` stays unhealthy until `models/xgb-0001.joblib` exists (see below).
4. `Invoke-RestMethod http://localhost:8000/health` returns 200.
5. Create the tables: `docker compose exec core-api alembic upgrade head`. Create the dev users (needs the `SEED_PASSWORD_*` lines in `.env`): `docker compose exec core-api python scripts/seed_dev.py`.

**Good to know:**

- `postgres`, `redis`, `core-api` and `inference-service` start by default. `nginx` and the four workers are in `docker-compose.yml` under `profiles: ["full"]` and are skipped until they have Dockerfiles, so never expect `--profile full` to work before then.
- `inference-service` needs `INTERNAL_API_TOKEN` in `.env` (at least 16 characters; compose refuses to start without it) and a model artifact in `models/`, which is gitignored: ask Bibek privately for `xgb-0001.joblib`. Without it the service starts but reports unhealthy (`GET /health` returns 503 `MODEL_NOT_LOADED`). That is expected and does not affect `core-api`.
- Postgres is published on host port **5433**; containers reach it as `postgres:5432`. The `localhost:5433` URL in `.env` is for tools running on your own machine (tests, Alembic, `uvicorn` in your venv). Inside the containers `docker-compose.yml` replaces `DATABASE_URL`, `REDIS_URL` and `INFERENCE_SERVICE_URL`.
- Changing `POSTGRES_PASSWORD` after the first start does **not** change the password inside an existing database volume. To reset: `docker compose down -v` (this deletes your local dev data), then `up`, migrate and seed again.
- Stop with `docker compose down` (data is kept). Logs: `docker compose logs -f core-api`.

## Running the tests
Run the suites separately from the repo root (a bare `pytest` also collects `core-api/tests`, which need their own path):

    $env:PYTHONPATH = ".;inference-service;inference-service/tests"
    python -m pytest tests -q
    python -m pytest inference-service\tests -q -s

The `core-api` tests need their own path and a separate test database:

    $env:PYTHONPATH = ".;core-api"
    $env:TEST_DATABASE_URL = "<URL of your test database>"
    python -m pytest core-api\tests -q

The real-artifact tests skip themselves when `models/`, `data/cache/` or `docs/split_boundaries.json` are missing.
If `pip` inside Docker is too slow on your network, download wheels on the host into `wheelhouse/` (gitignored); the inference-service Dockerfile uses it when present. The wheels must be Linux wheels for Python 3.11, because the image is Linux even on Windows:

    pip download --only-binary=:all: --python-version 3.11 --implementation cp --abi cp311 `
      --platform manylinux_2_28_x86_64 --platform manylinux_2_17_x86_64 --platform manylinux2014_x86_64 `
      -r inference-service\requirements-inference-service.txt -d wheelhouse