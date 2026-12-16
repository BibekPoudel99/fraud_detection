# Authentication design (S1-07)

## Implementation decisions

The Core API uses custom Redis-backed session middleware. It does not use
Starlette `SessionMiddleware` or `starsessions`, and it does not issue JWTs.

The browser receives an opaque `session` cookie. The corresponding Redis
record is stored under `auth:session:<session-id>` and contains the user ID,
email, and role. The middleware validates the record against the current
database user on each request. Inactive, soft-deleted, or changed account
identity/role records invalidate the session.

## Session lifecycle

- Login generates a fresh cryptographically random session ID.
- If a valid prior session cookie is supplied at login, its Redis record is
  deleted before the new session is created.
- Redis session expiry is configured by
  `SESSION_IDLE_TIMEOUT_SECONDS` (default: 1800 seconds).
- Authenticated requests renew the Redis idle TTL.
- Logout deletes the Redis record and expires the browser cookie.
- An expired, malformed, or unknown session cookie cannot authenticate.
- The cookie is HttpOnly and SameSite=Lax. Secure is controlled by
  `SESSION_COOKIE_SECURE`; production configuration requires it to be true.

## CSRF / Origin policy

For POST, PUT, PATCH, and DELETE requests, an Origin header is checked against
the request origin. A foreign or malformed Origin is rejected with HTTP 403.
Requests without an Origin header are allowed for non-browser clients.
Same-origin requests are allowed.

The middleware compares against the ASGI request base URL. When deployed
behind a reverse proxy, forwarded scheme/host handling must be configured and
verified so that the application observes the externally visible origin.
The current tests exercise the ASGI origin behavior; they do not by themselves
prove every production proxy configuration.

## Password handling

`app/services/passwords.py` is the shared password hashing and verification
implementation. It uses direct bcrypt with the pinned dependency
`bcrypt==4.0.1` and 12 rounds. Passwords exceeding bcrypt's 72-byte UTF-8
input limit are rejected; they are not truncated.

Registration and the development seed script use `hash_password()`.
Authentication uses `verify_password()`. Users CRUD must reuse this service
when its later implementation adds password creation or changes.

## Unknown-account timing mitigation

Login performs a bcrypt verification against a fixed dummy hash when the
email does not identify an active, non-deleted account. This reduces the
obvious timing difference caused by skipping bcrypt for unknown accounts.
It does not guarantee constant-time end-to-end responses: database lookup,
network, scheduling, and other application behavior can still vary.

Unknown email, incorrect password, inactive account, and soft-deleted account
return the same HTTP 401 detail: `Invalid email or password`.

## Verification scope

The authentication tests cover registration, customer-only role assignment,
login redirects, session rotation, Redis TTL renewal and real expiry, logout
and cookie replay, cookie flags, inactive/deleted account invalidation,
dummy-hash use, and Origin checks.

The Redis expiry integration test uses local Redis. The ordinary endpoint
tests use the test Redis fake. Users CRUD integration remains pending its
separate implementation task.
