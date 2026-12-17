"""Resolve authenticated users from opaque server-side Redis sessions."""

import json
import re
from urllib.parse import urlsplit

from fastapi import Request
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from app.config import get_settings
from app.constants import SESSION_COOKIE_NAME
from app.db import get_sessionmaker
from app.deps import CurrentUser
from app.models import User


SESSION_KEY_PREFIX = "auth:session:"
SESSION_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{40,100}$")

CSRF_PROTECTED_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _clear_cookie(response: Response) -> None:
    """Expire an invalid browser-side session cookie."""
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=get_settings().session_cookie_secure,
        samesite="lax",
    )


class RedisSessionMiddleware(BaseHTTPMiddleware):
    """Load the current user from Redis; never trust browser-supplied identity."""

    async def dispatch(self, request: Request, call_next) -> Response:
        request.state.user = None

        session_id = request.cookies.get(SESSION_COOKIE_NAME)
        redis = getattr(request.app.state, "redis", None)
        clear_cookie = False

        if session_id is not None:
            if not SESSION_ID_PATTERN.fullmatch(session_id):
                clear_cookie = True
            else:
                if redis is None:
                    return JSONResponse(
                        {"detail": "Session service unavailable"},
                        status_code=503,
                    )

                session_key = f"{SESSION_KEY_PREFIX}{session_id}"

                try:
                    stored_session = await redis.get(session_key)

                    if stored_session is not None:
                        try:
                            session_data = json.loads(stored_session)

                            if (
                                not isinstance(session_data, dict)
                                or set(session_data) != {"user_id", "email", "role"}
                                or isinstance(session_data["user_id"], bool)
                                or not isinstance(session_data["user_id"], int)
                                or not isinstance(session_data["email"], str)
                                or not isinstance(session_data["role"], str)
                            ):
                                raise ValueError("Invalid session payload")

                        except (TypeError, ValueError, json.JSONDecodeError):
                            await redis.delete(session_key)
                            clear_cookie = True
                        else:
                            async with get_sessionmaker()() as db:
                                user = await db.scalar(
                                    select(User).where(
                                        User.id == session_data["user_id"],
                                        User.is_active.is_(True),
                                        User.deleted_at.is_(None),
                                    )
                                )

                            if (
                                user is None
                                or user.email != session_data["email"]
                                or user.role.name != session_data["role"]
                            ):
                                await redis.delete(session_key)
                                clear_cookie = True
                            else:
                                request.state.user = CurrentUser(
                                    id=user.id,
                                    email=user.email,
                                    role=user.role.name,
                                )
                                await redis.expire(
                                    session_key,
                                    request.app.state.session_idle_timeout_seconds,
                                )
                    else:
                        clear_cookie = True

                except RedisError:
                    return JSONResponse(
                        {"detail": "Session service unavailable"},
                        status_code=503,
                    )
                except SQLAlchemyError:
                    return JSONResponse(
                        {"detail": "Authentication service unavailable"},
                        status_code=503,
                    )

        if request.method.upper() in CSRF_PROTECTED_METHODS:
            origin = request.headers.get("origin")

            # A browser session cookie makes this a cookie-authenticated
            # mutation. Require Origin in that case to prevent CSRF.
            # Cookie-less clients may omit Origin, but any supplied Origin
            # must still match the request origin.
            if origin is None and session_id is not None:
                return JSONResponse(
                    {"detail": "Origin header required for session-authenticated request"},
                    status_code=403,
                )

            if origin is not None:
                try:
                    supplied_origin = urlsplit(origin)
                    request_origin = urlsplit(str(request.base_url))

                    valid_origin = (
                        supplied_origin.scheme.lower()
                        == request_origin.scheme.lower()
                        and supplied_origin.netloc.casefold()
                        == request_origin.netloc.casefold()
                        and supplied_origin.path == ""
                        and supplied_origin.query == ""
                        and supplied_origin.fragment == ""
                        and supplied_origin.username is None
                        and supplied_origin.password is None
                    )
                except ValueError:
                    valid_origin = False

                if not valid_origin:
                    return JSONResponse(
                        {"detail": "Cross-origin request rejected"},
                        status_code=403,
                    )

        response = await call_next(request)

        if clear_cookie:
            _clear_cookie(response)

        elif (
            request.state.user is not None
            and session_id is not None
            and request.url.path not in {"/auth/logout", "/auth/login"}
        ):
            settings = get_settings()

            response.set_cookie(
                key=SESSION_COOKIE_NAME,
                value=session_id,
                max_age=settings.session_idle_timeout_seconds,
                httponly=True,
                secure=settings.session_cookie_secure,
                samesite="lax",
                path="/",
            )

        return response
