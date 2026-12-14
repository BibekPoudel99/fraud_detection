"""Idempotently seed application roles and register the development Random Forest model."""

import asyncio
import sys

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db import get_engine
from app.models import ModelVersion, Role


ROLES = {
    "admin": "System administrator",
    "fraud_analyst": "Fraud analyst responsible for reviewing flagged transactions",
    "customer": "Standard customer account",
}

MODEL_VERSION = "random-forest-v1.0.0"

MODEL_METADATA = {
    "algorithm": "RandomForestClassifier",
    "hyperparameters": {
        "n_estimators": 50,
        "max_depth": 16,
        "max_samples": 0.1,
        "min_samples_leaf": 2,
        "max_features": "sqrt",
        "class_weight": "balanced_subsample",
        "n_jobs": 2,
        "random_state": 42,
        "candidate": "baseline",
        "experiment": "full_12_features",
        "artifact_validation_threshold": 0.7199605876769428,
    },
    "library_versions": {
        "scikit-learn": "1.9.1",
        "numpy": "2.4.6",
        "joblib": "1.6.0",
    },
    "feature_schema_version": "1.0.0",
    # Development-only decision thresholds. Not approved production thresholds.
    "threshold_review": 0.50,
    "threshold_high_risk": 0.90,
    "metrics": {
        "evaluation_split": "validation",
        "candidate": "baseline",
        "experiment": "full_12_features",
        "feature_count": 12,
        "feature_names": [
            "type_is_transfer",
            "log_amount",
            "log_orig_balance_before",
            "amount_to_orig_balance",
            "orig_balance_zero",
            "orig_drained",
            "orig_balance_error",
            "dest_balance_error",
            "dest_old_balance_zero",
            "dest_new_balance_zero",
            "dest_inbound_transfer_count_24h",
            "dest_has_prior_inbound_transfer",
        ],
        "artifact_validation_threshold": 0.7199605876769428,
        "validation_average_precision": 1.0,
        "validation_precision": 1.0,
        "validation_recall": 1.0,
        "validation_f1": 1.0,
        "validation_confusion_matrix": [
            [423278, 0],
            [0, 570],
        ],
        "training_rows": 1938484,
        "validation_rows": 423848,
        "training_fraud": 3633,
        "validation_fraud": 570,
    },
    # This is the path inside the inference-service container.
    "artifact_path": "/app/models/random_forest_v1.0.0.joblib",
}


async def bootstrap() -> None:
    engine = get_engine()
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    try:
        async with session_factory() as session:
            async with session.begin():
                # Seed roles without overwriting existing role descriptions.
                existing_roles = set(
                    (await session.scalars(select(Role.name))).all()
                )

                for name, description in ROLES.items():
                    if name not in existing_roles:
                        session.add(Role(name=name, description=description))
                        print(f"Role queued for creation: {name}")
                    else:
                        print(f"Role already exists: {name}")

                # Append-only model registration: never silently update an existing row.
                existing_model = await session.get(ModelVersion, MODEL_VERSION)

                if existing_model is None:
                    session.add(
                        ModelVersion(
                            version=MODEL_VERSION,
                            **MODEL_METADATA,
                        )
                    )
                    print(f"Model queued for registration: {MODEL_VERSION}")
                else:
                    mismatches = []

                    for field, expected in MODEL_METADATA.items():
                        actual = getattr(existing_model, field)
                        if actual != expected:
                            mismatches.append(field)

                    if mismatches:
                        raise RuntimeError(
                            f"Existing model registration '{MODEL_VERSION}' "
                            "does not match this script. No changes committed. "
                            f"Mismatched fields: {', '.join(mismatches)}"
                        )

                    print(f"Model already registered and verified: {MODEL_VERSION}")

        print("\nBootstrap completed successfully.")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    try:
        asyncio.run(bootstrap())
    except Exception as exc:
        print(f"\nBOOTSTRAP FAILED: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
