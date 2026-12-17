"""SQL-backed dashboard and report aggregates for Sprint 2 B5."""

from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import extract, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.constants import REVIEW_STATUSES, RISK_TIERS, TRANSACTION_SOURCES
from app.models import (
    AuditLog,
    FraudPrediction,
    ModelVersion,
    Transaction,
)
from app.services.prediction_queries import latest_audit_id_subquery


LATENCY_NOTE = (
    "Replay latency is meaningful only when the replay rate is below "
    "consumer capacity; higher replay rates can measure queueing delay "
    "rather than normal near-real-time processing."
)


def validate_reporting_dates(
    date_from: datetime | None,
    date_to: datetime | None,
) -> None:
    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="date_from must be less than or equal to date_to",
        )


def _date_filtered(statement, date_from, date_to):
    if date_from is not None:
        statement = statement.where(
            FraudPrediction.decision_written_at >= date_from
        )
    if date_to is not None:
        statement = statement.where(
            FraudPrediction.decision_written_at <= date_to
        )
    return statement


async def _tier_counts(db, date_from, date_to) -> dict:
    statement = (
        select(
            FraudPrediction.risk_tier,
            func.count(FraudPrediction.id),
        )
        .join(
            Transaction,
            Transaction.transaction_id == FraudPrediction.transaction_id,
        )
        .group_by(FraudPrediction.risk_tier)
    )
    rows = (
        await db.execute(_date_filtered(statement, date_from, date_to))
    ).all()

    counts = {tier: 0 for tier in RISK_TIERS}
    for tier, count in rows:
        if tier in counts:
            counts[tier] = int(count)

    total = sum(counts.values())
    flagged = counts["REVIEW"] + counts["HIGH_RISK"]

    return {
        "counts": counts,
        "total": total,
        "flagged_count": flagged,
        "flagged_share": flagged / total if total else 0.0,
    }


async def _source_counts(db, date_from, date_to) -> dict:
    statement = (
        select(Transaction.source, func.count(FraudPrediction.id))
        .join(
            FraudPrediction,
            FraudPrediction.transaction_id == Transaction.transaction_id,
        )
        .group_by(Transaction.source)
    )
    rows = (
        await db.execute(_date_filtered(statement, date_from, date_to))
    ).all()

    counts = {source: 0 for source in TRANSACTION_SOURCES}
    for source, count in rows:
        if source in counts:
            counts[source] = int(count)
    return counts


async def _review_counts(db, date_from, date_to) -> dict:
    latest_audit_id = latest_audit_id_subquery()
    status_expression = func.coalesce(AuditLog.review_status, "PENDING")

    statement = (
        select(status_expression, func.count(FraudPrediction.id))
        .join(
            Transaction,
            Transaction.transaction_id == FraudPrediction.transaction_id,
        )
        .outerjoin(AuditLog, AuditLog.id == latest_audit_id)
        .group_by(status_expression)
    )
    rows = (
        await db.execute(_date_filtered(statement, date_from, date_to))
    ).all()

    counts = {review_status: 0 for review_status in REVIEW_STATUSES}
    for review_status, count in rows:
        if review_status in counts:
            counts[review_status] = int(count)
    return counts


async def _trend(
    db,
    date_from,
    date_to,
    *,
    replay_only: bool,
) -> dict:
    if replay_only:
        statement = (
            select(
                Transaction.step,
                FraudPrediction.risk_tier,
                func.count(FraudPrediction.id),
            )
            .join(
                Transaction,
                Transaction.transaction_id == FraudPrediction.transaction_id,
            )
            .where(Transaction.source == "replay")
            .group_by(Transaction.step, FraudPrediction.risk_tier)
            .order_by(Transaction.step.asc())
        )
        rows = (
            await db.execute(_date_filtered(statement, date_from, date_to))
        ).all()
        bucket_name = "step"
        bucket_value = lambda value: value
    else:
        hour_bucket = func.date_trunc(
            "hour", FraudPrediction.decision_written_at
        )
        statement = (
            select(
                hour_bucket,
                FraudPrediction.risk_tier,
                func.count(FraudPrediction.id),
            )
            .join(
                Transaction,
                Transaction.transaction_id == FraudPrediction.transaction_id,
            )
            .group_by(hour_bucket, FraudPrediction.risk_tier)
            .order_by(hour_bucket.asc())
        )
        rows = (
            await db.execute(_date_filtered(statement, date_from, date_to))
        ).all()
        bucket_name = "hour"
        bucket_value = lambda value: value.isoformat() if value else None

    grouped = {}
    for bucket, tier, count in rows:
        key = bucket_value(bucket)
        if key not in grouped:
            grouped[key] = {
                "bucket": key,
                "total": 0,
                "risk_tier_counts": {tier_name: 0 for tier_name in RISK_TIERS},
            }
        grouped[key]["risk_tier_counts"][tier] = int(count)
        grouped[key]["total"] += int(count)

    return {
        "bucket_type": bucket_name,
        "items": list(grouped.values()),
    }


async def _latency(db, date_from, date_to) -> dict:
    duration_ms = (
        extract(
            "epoch",
            FraudPrediction.decision_written_at
            - FraudPrediction.event_ingested_at,
        )
        * 1000.0
    )

    statement = select(
        func.count(FraudPrediction.id),
        func.percentile_cont(0.50).within_group(duration_ms),
        func.percentile_cont(0.95).within_group(duration_ms),
        func.max(duration_ms),
        func.percentile_cont(0.50).within_group(
            FraudPrediction.inference_ms
        ),
        func.percentile_cont(0.95).within_group(
            FraudPrediction.inference_ms
        ),
    ).join(
        Transaction,
        Transaction.transaction_id == FraudPrediction.transaction_id,
    ).where(
        Transaction.source == "replay",
        FraudPrediction.event_ingested_at.is_not(None),
    )

    row = (
        await db.execute(_date_filtered(statement, date_from, date_to))
    ).one()

    def number_or_zero(value):
        return float(value) if value is not None else 0.0

    return {
        "count": int(row[0] or 0),
        "decision_latency_ms": {
            "median": number_or_zero(row[1]),
            "p95": number_or_zero(row[2]),
            "max": number_or_zero(row[3]),
        },
        "inference_ms": {
            "median": number_or_zero(row[4]),
            "p95": number_or_zero(row[5]),
        },
    }


async def _model_snapshot(db) -> dict | None:
    model = await db.scalar(
        select(ModelVersion)
        .order_by(
            ModelVersion.created_at.desc(),
            ModelVersion.version.asc(),
        )
        .limit(1)
    )
    if model is None:
        return None

    metrics = model.metrics or {}
    return {
        "version": model.version,
        "algorithm": model.algorithm,
        "threshold_review": model.threshold_review,
        "threshold_high_risk": model.threshold_high_risk,
        "feature_schema_version": model.feature_schema_version,
        "metrics": metrics,
        "validation_metrics": metrics.get("validation"),
        "test_metrics": metrics.get("test"),
        "registered_at": model.created_at,
    }


async def build_reporting_summary(
    db: AsyncSession,
    *,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    include_model_snapshot: bool = False,
) -> dict:
    """Build summary blocks from bounded SQL aggregate queries."""
    validate_reporting_dates(date_from, date_to)

    # Default the complete summary to the latest 24 hours when no
    # explicit reporting bounds are supplied.
    effective_date_from = date_from
    effective_date_to = date_to
    if effective_date_from is None and effective_date_to is None:
        effective_date_to = datetime.now(timezone.utc)
        effective_date_from = effective_date_to - timedelta(hours=24)

    tiers = await _tier_counts(
        db, effective_date_from, effective_date_to
    )
    sources = await _source_counts(
        db, effective_date_from, effective_date_to
    )
    reviews = await _review_counts(
        db, effective_date_from, effective_date_to
    )

    replay_total = sources["replay"]
    selected_total = tiers["total"]
    replay_only = selected_total > 0 and replay_total == selected_total

    trend = await _trend(
        db,
        effective_date_from,
        effective_date_to,
        replay_only=replay_only,
    )
    latency = await _latency(
        db, effective_date_from, effective_date_to
    )

    result = {
        "date_from": effective_date_from,
        "date_to": effective_date_to,
        "prediction_counts": tiers["counts"],
        "total_predictions": tiers["total"],
        "flagged_count": tiers["flagged_count"],
        "flagged_share": tiers["flagged_share"],
        "flagged_share_label": (
            "Model-flagged share of predictions; not a confirmed fraud rate."
        ),
        "source_counts": sources,
        "review_status_counts": reviews,
        "trend": trend,
        "replay_latency": latency,
        "note": LATENCY_NOTE,
    }

    if include_model_snapshot:
        result["model_snapshot"] = await _model_snapshot(db)

    return result
