# Security checklist

This records controls implemented and exercised in the current core API. It is
not a substitute for the deferred Step 5 clean-clone and end-to-end checks.

| Area | Enforcement | Evidence |
| --- | --- | --- |
| Authentication and roles | `require_user` returns 401 without a session; `require_role` returns 403 for disallowed roles. User identity is loaded from Redis and rechecked against the active database user. | `core-api/tests/test_access_control.py`; `core-api/tests/test_users.py`; `core-api/tests/test_auth.py` |
| Route registration | Registered non-public HTTP routes must have a user or internal-token boundary; the role matrix covers browser/API pages, and the user CRUD and WebSocket suites cover their route families. | `test_every_non_public_api_route_has_an_access_control_boundary`; `test_role_access_matrix`; `test_all_users_routes_are_admin_only`; `core-api/tests/test_ws.py` |
| Worker endpoints | Internal prediction writes require the token middleware, are transactional, and duplicate delivery does not broadcast. NEPSE work remains on hold. | `core-api/tests/test_internal_predictions.py` |
| Browser request origin | State-changing requests with an `Origin` must match the request origin. SameSite=Lax cookies add browser-side cross-site protection; requests without an Origin remain supported for non-browser clients. | `core-api/tests/test_auth.py::test_csrf_rejects_foreign_origin_for_anonymous_auth_requests`; `test_csrf_rejects_foreign_origin_for_state_changing_routes` |
| Session lifecycle | Login rotates the session ID; Redis stores the session with an idle TTL, authenticated requests renew it, expired sessions are rejected, and logout deletes the server-side session and expires the cookie. | `core-api/tests/test_auth.py::test_login_rotates_previous_session_id`; `test_expired_redis_session_is_rejected_and_cookie_cleared`; `test_authenticated_request_renews_redis_idle_ttl`; `test_login_me_and_logout`; `test_logout_cookie_replay_is_rejected` |
| Prediction data | Prediction lists, browser review details, and WebSocket payloads omit feature vectors; the feed also omits account names. | `core-api/tests/test_read_apis.py::test_prediction_log_filters_latest_review_and_omits_features`; `core-api/tests/test_reviews.py`; `core-api/tests/test_internal_predictions.py`; `core-api/tests/test_ws.py` |
| Append-only records | Database triggers reject UPDATE/DELETE on predictions, model versions, and ETL runs; audit rows allow only `review_status` updates. | `core-api/alembic/versions/c730f6b2e8a1_append_only_guards.py`; `core-api/tests/test_append_only.py` |
| Frontend output | User-controlled values are inserted with `textContent` or DOM text nodes; no API response is interpolated into HTML. | Static review of `core-api/app/static/js/app.js`; browser-level UI validation remains for Step 5. |

The database triggers do not prevent `TRUNCATE` or actions by a PostgreSQL
superuser. WebSocket fan-out is in-process; deployments with multiple API
workers need a shared pub/sub transport.
