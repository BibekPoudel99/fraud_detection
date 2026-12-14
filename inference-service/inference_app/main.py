"""inference-service: POST /predict and GET /health (docs/API_CONTRACT.md sections 3-7, 13).

Stateless: no database, no Redis. Loads one artifact at startup and scores what it is given.
Run: uvicorn inference_app.main:create_app --factory --host 0.0.0.0 --port 8001
"""

from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from shared.schemas.predict import (
    ErrorCode,
    ErrorResponse,
    Prediction,
    PredictRequest,
    PredictResponse,
    tier_for,
)

from .config import Settings
from .errors import ServiceError
from .model_store import LoadedModel, ModelLoadError, load_model
from .security import require_internal_token

logger = logging.getLogger("inference_app")


def _error_response(status_code: int, body: ErrorResponse) -> JSONResponse:
    return JSONResponse(status_code=status_code, content=body.model_dump(mode="json", exclude_none=True))


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings if settings is not None else Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.model = None
        app.state.load_error = None
        try:
            app.state.model = load_model(settings.model_artifact_path)
        except ModelLoadError as exc:
            # Stay up but unhealthy: /health and /predict answer 503 MODEL_NOT_LOADED, which is
            # what the contract and the Compose healthcheck expect (not a crash loop).
            app.state.load_error = str(exc)
            logger.error("model not loaded: %s", exc)
        yield

    app = FastAPI(title="inference-service", lifespan=lifespan)
    app.state.settings = settings
    app.state.model = None
    app.state.load_error = None

    @app.exception_handler(ServiceError)
    async def _service_error(_: Request, exc: ServiceError) -> JSONResponse:
        return _error_response(exc.status_code, exc.body)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Same {"detail": [...]} shape as FastAPI's default 422 (API_CONTRACT section 7), but without
        # the echoed `input` and `ctx`. Found by test: for a body containing NaN the default handler
        # tries to echo the NaN back, JSON encoding refuses it, and the caller gets a 500 instead of
        # a 422. Not echoing request values is also the safer behaviour for an internal API.
        detail = [
            {"type": e.get("type"), "loc": list(e.get("loc", ())), "msg": e.get("msg")}
            for e in exc.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": detail})

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("unexpected error")
        return _error_response(
            500, ErrorResponse(code=ErrorCode.INTERNAL_ERROR, message="Internal error.")
        )

    def _loaded_model(request: Request) -> LoadedModel:
        model = request.app.state.model
        if model is None:
            raise ServiceError(
                503, ErrorCode.MODEL_NOT_LOADED, "Model artifact is not loaded."
            )
        return model

    @app.get("/health")
    def health(request: Request) -> dict[str, str]:
        # No token: it reveals only up/down, and the Compose healthcheck should not carry the secret.
        _loaded_model(request)
        return {"status": "ok"}

    @app.post(
        "/predict",
        response_model=PredictResponse,
        dependencies=[Depends(require_internal_token)],
    )
    def predict(req: PredictRequest, request: Request) -> PredictResponse:
        # Order of checks: token (dependency, 401) -> body validation (422) -> model loaded (503)
        # -> schema version (409) -> per-instance feature names (409).
        started = time.perf_counter()
        model = _loaded_model(request)

        if req.feature_schema_version != model.feature_schema_version:
            raise ServiceError(
                409,
                ErrorCode.FEATURE_SCHEMA_MISMATCH,
                f"feature_schema_version {req.feature_schema_version!r} does not match the "
                f"model's {model.feature_schema_version!r}.",
                expected_feature_schema_version=model.feature_schema_version,
            )

        expected = set(model.feature_names)
        for inst in req.instances:
            got = set(inst.features)
            if got != expected:
                raise ServiceError(
                    409,
                    ErrorCode.FEATURE_SCHEMA_MISMATCH,
                    f"features of transaction {inst.transaction_id!r} do not match the model's "
                    "feature names.",
                    expected_feature_schema_version=model.feature_schema_version,
                    missing_features=sorted(expected - got),
                    unexpected_features=sorted(got - expected),
                )

        probabilities = model.fraud_probabilities([dict(i.features) for i in req.instances])
        predictions = [
            Prediction(
                transaction_id=inst.transaction_id,
                fraud_probability=p,
                risk_tier=tier_for(p, model.thresholds),
            )
            for inst, p in zip(req.instances, probabilities, strict=True)
        ]
        # inference_ms covers this handler (name check, scoring, response build). It starts after
        # JSON parsing and schema validation, which FastAPI does before the handler runs.
        return PredictResponse(
            model_version=model.model_version,
            feature_schema_version=model.feature_schema_version,
            thresholds=model.thresholds,
            predictions=predictions,
            inference_ms=(time.perf_counter() - started) * 1000.0,
        )

    return app