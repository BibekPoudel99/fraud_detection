"""Helpers for the inference-service tests. Kept out of conftest.py because core-api/tests has a
conftest.py too, and importing a module called 'conftest' would pick whichever was loaded first."""

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from shared.features import FEATURE_NAMES, FEATURE_SCHEMA_VERSION

TOKEN = "unit-test-token-0123456789abcdef"
HEADERS = {"X-Internal-Token": TOKEN}
THRESHOLDS = {"review": 0.30, "high_risk": 0.80}


def make_artifact(**overrides) -> dict:
    rng = np.random.default_rng(0)
    frame = pd.DataFrame(rng.normal(size=(300, len(FEATURE_NAMES))), columns=list(FEATURE_NAMES))
    y = (frame["log_amount"] + 0.3 * rng.normal(size=300) > 0).astype(int)
    estimator = make_pipeline(StandardScaler(), LogisticRegression()).fit(frame, y)
    artifact = {
        "model_version": "test-0001",
        "algorithm": "logistic_regression",
        "estimator": estimator,
        "feature_names": list(FEATURE_NAMES),
        "feature_schema_version": FEATURE_SCHEMA_VERSION,
        "thresholds": dict(THRESHOLDS),
    }
    artifact.update(overrides)
    return artifact


def valid_features(**overrides) -> dict:
    values = {name: 0.0 for name in FEATURE_NAMES}
    values.update(overrides)
    return values


def request_body(*instances, version: str = FEATURE_SCHEMA_VERSION) -> dict:
    return {
        "feature_schema_version": version,
        "instances": [{"transaction_id": tid, "features": feats} for tid, feats in instances],
    }


class FakeEstimator:
    """Returns the value of the log_amount column as the fraud probability, so tests can place
    a score exactly on a threshold."""

    classes_ = np.array([0, 1])

    def predict_proba(self, frame: pd.DataFrame) -> np.ndarray:
        p = frame["log_amount"].to_numpy(dtype="float64")
        return np.column_stack([1.0 - p, p])