"""Load and validate one model artifact (API_CONTRACT section 2).

The artifact is a joblib dict written by notebooks/03_baseline_models.ipynb. Keys used here:
model_version, estimator, feature_names, feature_schema_version, thresholds.
The other keys (hyperparameters, validation_metrics, ...) are provenance and are not needed to score.

Trust note: joblib.load is pickle. It executes code from the file, so the artifact must come
from our own training run. In compose it is mounted read-only and never uploaded by a user.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import pandas as pd
from pydantic import ValidationError

from shared.features import FEATURE_NAMES, FEATURE_SCHEMA_VERSION
from shared.schemas.predict import Thresholds

logger = logging.getLogger(__name__)

REQUIRED_KEYS = ("model_version", "estimator", "feature_names", "feature_schema_version", "thresholds")


class ModelLoadError(Exception):
    """The artifact is missing, unreadable, or inconsistent with the code that will serve it."""


@dataclass(frozen=True)
class LoadedModel:
    model_version: str
    feature_schema_version: str
    feature_names: tuple[str, ...]
    thresholds: Thresholds
    estimator: Any
    fraud_column: int  # column of predict_proba that belongs to class 1 (fraud)

    def fraud_probabilities(self, rows: list[dict[str, float]]) -> list[float]:
        """Score rows (dicts of name -> number). Columns are selected by NAME in the artifact's order."""
        frame = pd.DataFrame(rows, columns=list(self.feature_names), dtype="float64")
        proba = self.estimator.predict_proba(frame)
        out = []
        for value in proba[:, self.fraud_column]:
            p = float(value)
            # Rounding guard only: a probability of 1.0000000000000002 is not a bug worth a 500.
            # NaN is not rescued (comparisons with NaN are false), so it still fails loudly.
            out.append(min(max(p, 0.0), 1.0) if not math.isnan(p) else p)
        return out


def load_model(path: Path) -> LoadedModel:
    path = Path(path)
    if not path.is_file():
        raise ModelLoadError(f"model artifact not found: {path}")
    try:
        artifact = joblib.load(path)
    except Exception as exc:  # noqa: BLE001 - any unpickling failure is a load failure
        raise ModelLoadError(f"could not read artifact {path}: {exc!r}") from exc

    if not isinstance(artifact, dict):
        raise ModelLoadError(f"artifact must be a dict, got {type(artifact).__name__}")
    missing = [k for k in REQUIRED_KEYS if k not in artifact]
    if missing:
        raise ModelLoadError(f"artifact is missing required keys: {missing}")

    names = tuple(artifact["feature_names"])
    if names != FEATURE_NAMES:
        raise ModelLoadError(
            "artifact feature_names differ from shared.features.FEATURE_NAMES "
            "(names or order): the artifact and the shared feature function are out of step"
        )

    version = artifact["feature_schema_version"]
    if version != FEATURE_SCHEMA_VERSION:
        raise ModelLoadError(
            f"artifact feature_schema_version {version!r} != code FEATURE_SCHEMA_VERSION "
            f"{FEATURE_SCHEMA_VERSION!r}"
        )

    model_version = artifact["model_version"]
    if not isinstance(model_version, str) or not (1 <= len(model_version) <= 64):
        raise ModelLoadError("model_version must be a string of 1 to 64 characters")

    try:
        thresholds = Thresholds.model_validate(artifact["thresholds"])
    except ValidationError as exc:
        raise ModelLoadError(f"artifact thresholds are invalid: {exc}") from exc

    estimator = artifact["estimator"]
    if not callable(getattr(estimator, "predict_proba", None)):
        raise ModelLoadError("estimator has no predict_proba")
    classes = list(getattr(estimator, "classes_", []))
    if 1 not in classes:
        raise ModelLoadError(f"estimator.classes_ must contain the fraud class 1, got {classes}")

    model = LoadedModel(
        model_version=model_version,
        feature_schema_version=version,
        feature_names=names,
        thresholds=thresholds,
        estimator=estimator,
        fraud_column=classes.index(1),
    )

    # Smoke prediction: version or ABI problems surface at startup, not on the first request.
    try:
        probe = model.fraud_probabilities([{name: 0.0 for name in names}])
    except Exception as exc:  # noqa: BLE001
        raise ModelLoadError(f"smoke prediction failed: {exc!r}") from exc
    if len(probe) != 1 or not (0.0 <= probe[0] <= 1.0):
        raise ModelLoadError(f"smoke prediction returned {probe!r}")

    logger.info("loaded %s (schema %s) from %s", model_version, version, path)
    return model