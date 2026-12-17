"""Read-only model registry and ETL-run APIs."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.constants import RoleName, RISK_TIERS
from app.db import get_db
from app.deps import CurrentUser, require_role
from app.models.audit import EtlRun
from app.models.prediction import FraudPrediction, ModelVersion
from app.pagination import PageParams, page_params
from app.pagination import paginate


router = APIRouter(tags=["model logs"])
ANALYST_ROLES = (RoleName.ADMIN, RoleName.FRAUD_ANALYST)


def _model_payload(model: ModelVersion, tier_counts: dict[str, int]) -> dict:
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
        "prediction_counts": tier_counts,
    }


async def _tier_counts(db: AsyncSession, version: str | None = None):
    statement = select(
        FraudPrediction.model_version,
        FraudPrediction.risk_tier,
        func.count(),
    ).group_by(FraudPrediction.model_version, FraudPrediction.risk_tier)
    if version is not None:
        statement = statement.where(FraudPrediction.model_version == version)
    rows = (await db.execute(statement)).all()
    counts: dict[str, dict[str, int]] = {}
    for model_version, tier, count in rows:
        counts.setdefault(
            model_version, {risk_tier: 0 for risk_tier in RISK_TIERS}
        )[tier] = count
    return counts


@router.get("/api/models")
async def list_models(
    user: CurrentUser = Depends(require_role(*ANALYST_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    models = list(
        (
            await db.scalars(
                select(ModelVersion).order_by(
                    ModelVersion.created_at.desc(), ModelVersion.version.desc()
                )
            )
        ).all()
    )
    counts = await _tier_counts(db)
    return {
        "items": [
            _model_payload(
                model,
                counts.get(model.version, {tier: 0 for tier in RISK_TIERS}),
            )
            for model in models
        ],
        "total": len(models),
    }


@router.get("/api/models/{version}")
async def get_model(
    version: str,
    user: CurrentUser = Depends(require_role(*ANALYST_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    model = await db.get(ModelVersion, version)
    if model is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Model version not found")
    counts = await _tier_counts(db, version)
    return _model_payload(
        model, counts.get(version, {tier: 0 for tier in RISK_TIERS})
    )


@router.get("/api/etl-runs")
async def list_etl_runs(
    params: PageParams = Depends(page_params),
    user: CurrentUser = Depends(require_role(*ANALYST_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    page = await paginate(
        db,
        select(EtlRun).order_by(EtlRun.started_at.desc(), EtlRun.id.desc()),
        params,
    )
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
            for run in page.items
        ],
        "total": page.total,
        "page": page.page,
        "page_size": page.page_size,
        "pages": page.pages,
        "has_prev": page.has_prev,
        "has_next": page.has_next,
    }
