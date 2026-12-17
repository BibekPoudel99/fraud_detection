"""Read-only model-version and ETL-run logs for analysts and administrators."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.constants import RoleName
from app.db import get_db
from app.deps import CurrentUser, require_role
from app.models import EtlRun, FraudPrediction, ModelVersion
from app.pagination import PageParams, page_params

router = APIRouter(
    tags=["model and ETL logs"],
    dependencies=[Depends(require_role(RoleName.ADMIN, RoleName.FRAUD_ANALYST))],
)

RISK_COUNT_KEYS = ("APPROVE", "REVIEW", "HIGH_RISK")


def serialize_model(model: ModelVersion, counts: dict[str, int]) -> dict:
    """Serialize model metadata and its prediction counts."""
    return {
        "version": model.version,
        "algorithm": model.algorithm,
        "hyperparameters": model.hyperparameters,
        "library_versions": model.library_versions,
        "feature_schema_version": model.feature_schema_version,
        "threshold_review": model.threshold_review,
        "threshold_high_risk": model.threshold_high_risk,
        "metrics": model.metrics,
        "artifact_path": model.artifact_path,
        "created_at": model.created_at,
        "prediction_counts": counts,
        "prediction_count": sum(counts.values()),
    }


async def get_prediction_counts(
    db: AsyncSession,
    version: str,
) -> dict[str, int]:
    """Get prediction counts grouped by risk tier for one model version."""
    rows = (
        await db.execute(
            select(
                FraudPrediction.risk_tier,
                func.count(FraudPrediction.id),
            )
            .where(FraudPrediction.model_version == version)
            .group_by(FraudPrediction.risk_tier)
        )
    ).all()

    counts = {tier: 0 for tier in RISK_COUNT_KEYS}
    for tier, count in rows:
        if tier in counts:
            counts[tier] = count

    return counts


@router.get("/api/models")
async def list_models(
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(require_role(RoleName.ADMIN, RoleName.FRAUD_ANALYST)),
):
    """List registered model versions with prediction counts."""
    models = (
        await db.scalars(
            select(ModelVersion).order_by(
                ModelVersion.created_at.desc(),
                ModelVersion.version.asc(),
            )
        )
    ).all()

    count_rows = (
        await db.execute(
            select(
                FraudPrediction.model_version,
                FraudPrediction.risk_tier,
                func.count(FraudPrediction.id),
            )
            .group_by(
                FraudPrediction.model_version,
                FraudPrediction.risk_tier,
            )
        )
    ).all()

    counts_by_version = {
        model.version: {tier: 0 for tier in RISK_COUNT_KEYS}
        for model in models
    }

    for version, tier, count in count_rows:
        if version in counts_by_version and tier in counts_by_version[version]:
            counts_by_version[version][tier] = count

    return {
        "items": [
            serialize_model(model, counts_by_version[model.version])
            for model in models
        ],
        "total": len(models),
    }


@router.get("/api/models/{version}")
async def get_model(
    version: str,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(require_role(RoleName.ADMIN, RoleName.FRAUD_ANALYST)),
):
    """Return one model version and its prediction counts."""
    model = await db.get(ModelVersion, version)
    if model is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Model version not found",
        )

    counts = await get_prediction_counts(db, version)
    return serialize_model(model, counts)


@router.get("/api/etl-runs")
async def list_etl_runs(
    kind: str | None = Query(default=None, min_length=1, max_length=64),
    run_status: str | None = Query(
        default=None,
        alias="status",
        min_length=1,
        max_length=16,
    ),
    params: PageParams = Depends(page_params),
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(require_role(RoleName.ADMIN, RoleName.FRAUD_ANALYST)),
):
    """List ETL run records, newest first."""
    statement = select(EtlRun)

    if kind is not None:
        statement = statement.where(EtlRun.kind == kind)
    if run_status is not None:
        statement = statement.where(EtlRun.status == run_status)

    total = await db.scalar(
        select(func.count()).select_from(statement.subquery())
    )

    runs = (
        await db.scalars(
            statement.order_by(
                EtlRun.started_at.desc(),
                EtlRun.id.desc(),
            )
            .limit(params.page_size)
            .offset(params.offset)
        )
    ).all()

    return {
        "items": [
            {
                "id": run.id,
                "kind": run.kind,
                "feature_schema_version": run.feature_schema_version,
                "status": run.status,
                "started_at": run.started_at,
                "finished_at": run.finished_at,
                "details": run.details,
                "created_at": run.created_at,
            }
            for run in runs
        ],
        "total": total or 0,
        "page": params.page,
        "page_size": params.page_size,
    }
