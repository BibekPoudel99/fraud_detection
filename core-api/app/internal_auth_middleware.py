import hmac

from starlette.responses import JSONResponse

from app.config import get_settings


class InternalPredictionAuthMiddleware:
    """Authenticate internal prediction requests before FastAPI body validation."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (
            scope["type"] != "http"
            or scope.get("path") != "/internal/predictions"
            or scope.get("method") != "POST"
        ):
            await self.app(scope, receive, send)
            return

        supplied_tokens = [
            value
            for name, value in scope.get("headers", [])
            if name.lower() == b"x-internal-token"
        ]

        expected_token = (
            get_settings()
            .internal_api_token
            .get_secret_value()
            .encode("utf-8")
        )

        valid = (
            len(supplied_tokens) == 1
            and hmac.compare_digest(supplied_tokens[0], expected_token)
        )

        if not valid:
            response = JSONResponse(
                status_code=401,
                content={"detail": "Invalid internal token"},
            )
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)
