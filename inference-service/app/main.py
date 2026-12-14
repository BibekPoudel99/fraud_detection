import hmac
import time
from contextlib import asynccontextmanager

import numpy as np
from fastapi import FastAPI, Header, HTTPException, Request, status

from shared.schemas.predict import (
    PredictRequest,
    PredictResponse,
    RiskTier,
    Thresholds,
    tier_for,
)

from app.config import Settings, load_settings
from app.model_loader import load_model_artifact


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.settings = None
    app.state.model_bundle = None
    app.state.load_error = None

    try:
        settings = load_settings()
        model_bundle = load_model_artifact(settings.model_artifact_path)

        app.state.settings = settings
        app.state.model_bundle = model_bundle
    except Exception as exc:
        # Keep the service alive so /health can report not-ready (503).
        app.state.load_error = str(exc)

    yield


app = FastAPI(
    title="Fraud Detection Inference Service",
    version="1.0.0",
    lifespan=lifespan,
)


def require_internal_token(
    request: Request,
    supplied_token: str | None,
) -> Settings:
    settings = request.app.state.settings

    if settings is None or not supplied_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid internal token",
        )

    if not hmac.compare_digest(
        supplied_token,
        settings.internal_api_token,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid internal token",
        )

    return settings


@app.get("/health")
async def health(request: Request):
    if request.app.state.model_bundle is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Inference model is not ready",
        )

    return {
        "status": "healthy",
        "model_version": request.app.state.settings.model_version,
        "feature_schema_version": request.app.state.model_bundle[
            "feature_schema_version"
        ],
    }


@app.post("/predict", response_model=PredictResponse)
async def predict(
    payload: PredictRequest,
    request: Request,
    x_internal_token: str | None = Header(
        default=None,
        alias="X-Internal-Token",
    ),
):
    settings = require_internal_token(request, x_internal_token)

    bundle = request.app.state.model_bundle
    if bundle is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Inference model is not ready",
        )

    if payload.feature_schema_version != bundle["feature_schema_version"]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Feature schema version mismatch",
        )

    feature_names = bundle["feature_names"]

    rows = []
    for instance in payload.instances:
        supplied_names = set(instance.features.keys())
        expected_names = set(feature_names)

        if supplied_names != expected_names:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"Feature names must exactly match "
                    f"feature-schema-{bundle['feature_schema_version']}"
                ),
            )

        rows.append(
            [instance.features[name] for name in feature_names]
        )

    matrix = np.asarray(rows, dtype=np.float64)

    if not np.isfinite(matrix).all():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Feature values must be finite numbers",
        )

    thresholds = Thresholds(
        review=settings.review_threshold,
        high_risk=settings.high_risk_threshold,
    )

    start = time.perf_counter()

    try:
        model_input = matrix

        scaler = bundle["scaler"]
        if scaler is not None:
            model_input = scaler.transform(model_input)

        probabilities = bundle["model"].predict_proba(model_input)

        classes = list(bundle["model"].classes_)
        fraud_class_index = classes.index(1)

        fraud_probabilities = probabilities[:, fraud_class_index]

        if not np.isfinite(fraud_probabilities).all():
            raise ValueError("Model returned non-finite probabilities")

        if (
            (fraud_probabilities < 0.0)
            | (fraud_probabilities > 1.0)
        ).any():
            raise ValueError("Model returned probabilities outside [0, 1]")

    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Model inference failed",
        ) from exc

    inference_ms = (time.perf_counter() - start) * 1000.0

    predictions = []
    for instance, probability in zip(
        payload.instances,
        fraud_probabilities,
    ):
        score = float(probability)
        tier = tier_for(score, thresholds)

        predictions.append(
            {
                "transaction_id": instance.transaction_id,
                "fraud_probability": score,
                "risk_tier": tier,
            }
        )

    return PredictResponse(
        model_version=settings.model_version,
        feature_schema_version=bundle["feature_schema_version"],
        thresholds=thresholds,
        predictions=predictions,
        inference_ms=inference_ms,
    )