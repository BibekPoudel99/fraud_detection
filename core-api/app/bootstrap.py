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

MODEL_VERSION = "xgb-0001"

MODEL_METADATA = {
    "algorithm": "xgboost",
    "hyperparameters": {
        "n_estimators": 7,
        "learning_rate": 0.1,
        "subsample": 0.8,
        "colsample_bytree": 0.8,
        "tree_method": "hist",
        "eval_metric": "aucpr",
        "early_stopping_rounds": None,
        "max_depth": 4,
        "min_child_weight": 1,
        "scale_pos_weight": 532.5766584090284,
        "n_trees_chosen_by_early_stopping_on_validation": 7,
        "n_jobs": 8,
    },
    "library_versions": {
        "python": "3.11.5",
        "platform": "Windows-10-10.0.26300-SP0",
        "numpy": "2.4.6",
        "pandas": "3.0.5",
        "scikit-learn": "1.9.1",
        "xgboost": "3.2.0",
        "joblib": "1.6.0",
        "pyarrow": "25.0.1",
    },
    "feature_schema_version": "1.0.0",
    "threshold_review": 0.6987002789974213,
    "threshold_high_risk": 0.7088562846183777,
    "metrics": {
        "validation": {
            "pr_auc": 1.0,
            "review": {
                "tp": 561, "fp": 0, "fn": 9, "tn": 423278,
                "precision": 1.0,
                "recall": 0.9842105263157894,
                "f1": 0.9920424403183024,
                "flagged": 561,
                "flagged_per_1000": 1.323587701251392,
            },
            "high_risk": {
                "tp": 530, "fp": 0, "fn": 40, "tn": 423278,
                "precision": 1.0,
                "recall": 0.9298245614035088,
                "f1": 0.9636363636363636,
                "flagged": 530,
                "flagged_per_1000": 1.2504482739095146,
            },
        },
        "test": {
            "pr_auc": 0.9999999999999999,
            "review": {
                "tp": 1226, "fp": 0, "fn": 20, "tn": 273037,
                "precision": 1.0,
                "recall": 0.9839486356340289,
                "f1": 0.9919093851132686,
                "flagged": 1226,
                "flagged_per_1000": 4.469835899417754,
            },
            "high_risk": {
                "tp": 1154, "fp": 0, "fn": 92, "tn": 273037,
                "precision": 1.0,
                "recall": 0.9261637239165329,
                "f1": 0.9616666666666667,
                "flagged": 1154,
                "flagged_per_1000": 4.207333301735798,
            },
            "tiers": {
                "APPROVE": {"n": 273057, "fraud": 20},
                "REVIEW": {"n": 72, "fraud": 72},
                "HIGH_RISK": {"n": 1154, "fraud": 1154},
            },
        },
    },
    "artifact_path": "models/xgb-0001.joblib",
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
