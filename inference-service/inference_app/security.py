"""X-Internal-Token check for POST /predict (API_CONTRACT section 13, decision D-16)."""

import hmac

from fastapi import Header, Request

from shared.schemas.predict import ErrorCode

from .errors import ServiceError


def require_internal_token(
    request: Request,
    x_internal_token: str | None = Header(default=None),
) -> None:
    expected = request.app.state.settings.internal_api_token.get_secret_value()
    supplied = x_internal_token or ""
    # Constant-time comparison. Compared as bytes so a non-ASCII header value cannot
    # make compare_digest raise TypeError (it only accepts ASCII-only str).
    if not hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8")):
        raise ServiceError(401, ErrorCode.UNAUTHORIZED, "Missing or invalid X-Internal-Token.")