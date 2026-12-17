# Backend Security Checklist — Sprint 2 Member B

Scope: FastAPI core API, inference service, Redis-backed sessions, internal
worker endpoints, browser-facing APIs, and PostgreSQL persistence.

## Verified by automated tests

- [x] Route access-control inventory covers registered HTTP routes.
- [x] Browser mutation routes are inventoried separately from internal-token routes.
- [x] Session-authenticated unsafe requests reject missing Origin.
- [x] Cross-origin mutation requests are rejected.
- [x] Internal prediction endpoint rejects a missing or invalid internal token.
- [x] NEPSE API and internal route tests pass.
- [x] WebSocket authorization tests pass.
- [x] Prediction-list and review-detail responses explicitly omit raw model features.
- [x] Customer transaction history enforces transaction ownership.
- [x] Append-only database protections are deployed and verified for protected tables.

## Final verification still required

- [x] Run the strengthened feature-payload leakage and customer-role tests.
- [x] Classify all findings from the documented Git-history pattern scan; no real credentials were identified in the matches.
- [ ] Confirm no real credentials were committed; if any are found, rotate them and
      follow the repository's approved history-remediation process.
- [x] Verify `.env.example` contains placeholders only; real `.env` values are not copied into source control.
- [x] Run the complete Sprint 2 backend regression suite: core-api 332 passed, inference 50 passed/3 skipped, workers 58 passed; total 440 passed, 3 skipped, 0 failures.
- [x] Verify Compose health, database migration head b9a7c31d2e4f, workers, 28 HTTP API paths, and WebSocket registration.
- [ ] Review this checklist against all B1–B10 acceptance criteria before sign-off.

## Operational controls

- Keep session secrets and internal API tokens in environment configuration.
- Do not log passwords, session cookies, internal tokens, or raw feature vectors.
- Keep browser-facing response schemas explicit; do not serialize ORM models directly.
- Keep internal worker endpoints protected by the internal-token boundary.
- Preserve append-only audit and prediction history according to the project design.
- Treat prediction scores as decision-support estimates requiring human review.

## Sign-off

Status: In progress. This checklist is not a declaration that Sprint 2 is complete.
