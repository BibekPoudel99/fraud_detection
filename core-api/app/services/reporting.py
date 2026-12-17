"""Aggregated prediction and latency reporting queries."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Query, status
from sqlalchemy import extract, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditLog
from app.models.prediction import FraudPrediction, ModelVersion
from app.models.transaction import Transaction
from app.services.prediction_queries import latest_audit_id_for_prediction


LATENCY_NOTE = (
    "Replay latency is meaningful only when the replay rate is below "
    "the consumer's processing capacity."
)
DATA_ORIGIN_NOTE = (
    "Model metrics use synthetic PaySim data and do not establish performance "
    "on real transactions or Nepalese usage."
)


@dataclass(frozen=True)
class DateRange:
    date_from: datetime | None = None
    date_to: datetime | None = None


def report_date_range(
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
) -> DateRange:
    for name, value in (("date_from", date_from), ("date_to", date_to)):
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                f"{name} must include a timezone",
            )
    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "date_from must not be after date_to",
        )
    return DateRange(date_from=date_from, date_to=date_to)


def _apply_range(statement, date_range: DateRange):
    if date_range.date_from is not None:
        statement = statement.where(
            FraudPrediction.decision_written_at >= date_range.date_from
        )
    if date_range.date_to is not None:
        statement = statement.where(
            FraudPrediction.decision_written_at <= date_range.date_to
        )
    return statement


async def build_summary(
    db: AsyncSession,
    date_range: DateRange,
) -> dict:
    tier_rows = (
        await db.execute(
            _apply_range(
                select(FraudPrediction.risk_tier, func.count())
                .group_by(FraudPrediction.risk_tier),
                date_range,
            )
        )
    ).all()
    tier_counts = {tier: count for tier, count in tier_rows}
    for tier in ("APPROVE", "REVIEW", "HIGH_RISK"):
        tier_counts.setdefault(tier, 0)
    total = sum(tier_counts.values())
    flagged = tier_counts["REVIEW"] + tier_counts["HIGH_RISK"]

    source_rows = (
        await db.execute(
            _apply_range(
                select(Transaction.source, func.count())
                .join(
                    FraudPrediction,
                    FraudPrediction.transaction_id == Transaction.transaction_id,
                )
                .group_by(Transaction.source),
                date_range,
            )
        )
    ).all()
    source_counts = {source: count for source, count in source_rows}

    latest_review_status = func.coalesce(
        AuditLog.review_status, "PENDING"
    ).label("review_status")
    review_rows = (
        await db.execute(
            _apply_range(
                select(
                    latest_review_status,
                    func.count(),
                )
                .select_from(FraudPrediction)
                .outerjoin(
                    AuditLog,
                    AuditLog.id == latest_audit_id_for_prediction(),
                )
                .group_by("review_status"),
                date_range,
            )
        )
    ).all()
    review_counts = {review_status: count for review_status, count in review_rows}
    for review_status in ("PENDING", "CONFIRMED_FRAUD", "FALSE_POSITIVE"):
        review_counts.setdefault(review_status, 0)

    trend_from = date_range.date_from
    trend_to = date_range.date_to
    if trend_from is None and trend_to is None:
        trend_to = datetime.now(timezone.utc)
        trend_from = trend_to - timedelta(hours=24)
    elif trend_from is None:
        trend_from = trend_to - timedelta(hours=24)
    elif trend_to is None:
        trend_to = datetime.now(timezone.utc)

    bucket = func.date_trunc("hour", FraudPrediction.decision_written_at)
    trend_statement = (
        select(bucket, FraudPrediction.risk_tier, func.count())
        .where(
            FraudPrediction.decision_written_at >= trend_from,
            FraudPrediction.decision_written_at <= trend_to,
        )
        .group_by(bucket, FraudPrediction.risk_tier)
        .order_by(bucket.asc())
    )
    trend_rows = (await db.execute(trend_statement)).all()
    trends_by_hour: dict[datetime, dict] = {}
    for hour, tier, count in trend_rows:
        entry = trends_by_hour.setdefault(
            hour,
            {
                "hour": hour,
                "total": 0,
                "APPROVE": 0,
                "REVIEW": 0,
                "HIGH_RISK": 0,
            },
        )
        entry[tier] = count
        entry["total"] += count

    return {
        "total_predictions": total,
        "tier_counts": tier_counts,
        "flagged_share": flagged / total if total else 0.0,
        "source_counts": source_counts,
        "review_status_counts": review_counts,
        "trend": list(trends_by_hour.values()),
        "date_from": date_range.date_from,
        "date_to": date_range.date_to,
    }


async def build_latency_block(
    db: AsyncSession,
    date_range: DateRange,
) -> dict:
    latency_ms = extract(
        "epoch",
        FraudPrediction.decision_written_at - FraudPrediction.event_ingested_at,
    ) * 1000.0
    statement = _apply_range(
        select(
            func.count(FraudPrediction.id),
            func.percentile_cont(0.5).within_group(latency_ms),
            func.percentile_cont(0.95).within_group(latency_ms),
            func.max(latency_ms),
            func.percentile_cont(0.5).within_group(FraudPrediction.inference_ms),
            func.percentile_cont(0.95).within_group(FraudPrediction.inference_ms),
        )
        .select_from(FraudPrediction)
        .join(
            Transaction,
            Transaction.transaction_id == FraudPrediction.transaction_id,
        )
        .where(Transaction.source == "replay"),
        date_range,
    )
    row = (await db.execute(statement)).one()
    return {
        "count": row[0],
        "end_to_end_latency_ms": {
            "median": row[1],
            "p95": row[2],
            "max": row[3],
        },
        "inference_ms": {
            "median": row[4],
            "p95": row[5],
        },
        "note": LATENCY_NOTE,
    }


async def latest_model_snapshot(db: AsyncSession) -> dict | None:
    model = await db.scalar(
        select(ModelVersion).order_by(
            ModelVersion.created_at.desc(), ModelVersion.version.desc()
        ).limit(1)
    )
    if model is None:
        return None
    return {
        "version": model.version,
        "algorithm": model.algorithm,
        "feature_schema_version": model.feature_schema_version,
        "threshold_review": model.threshold_review,
        "threshold_high_risk": model.threshold_high_risk,
        "metrics": model.metrics,
        "created_at": model.created_at,
    }
