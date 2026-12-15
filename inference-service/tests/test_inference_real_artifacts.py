"""Parity of /predict with a direct estimator call, on the REAL artifacts and REAL validation rows.

Skipped when models/, the feature cache or docs/split_boundaries.json are missing (a teammate's
clone has none of the gitignored files). No label is read: only the 12 feature columns of the
first 1,000 validation rows are used.

What it proves: the service adds nothing between JSON and predict_proba (column order, dtype,
fraud-column choice, tiering). What it does not prove: that the model is any good (S1-11 did that).
"""

import json
from pathlib import Path

import joblib
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from inference_app.config import Settings
from inference_app.main import create_app
from inference_helpers import HEADERS, TOKEN
from shared.features import FEATURE_NAMES, FEATURE_SCHEMA_VERSION
from shared.schemas.predict import Thresholds, tier_for

ROOT = Path(__file__).resolve().parents[2]
MODELS = ROOT / "models"
CACHE = ROOT / "data" / "cache" / f"features_v{FEATURE_SCHEMA_VERSION}.parquet"
BOUNDARIES = ROOT / "docs" / "split_boundaries.json"
N_ROWS = 1000
CHUNK = 500  # the contract's cap; the same chunking is used for the direct call (see below)
TOLERANCE = {"rf-0001": 1e-12}


@pytest.fixture(scope="module")
def validation_rows():
    if not (CACHE.is_file() and BOUNDARIES.is_file()):
        pytest.skip("feature cache or docs/split_boundaries.json not present")
    bounds = json.loads(BOUNDARIES.read_text())["splits"]["validation"]
    frame = pd.read_parquet(CACHE)
    rows = frame.loc[(frame.index >= bounds["row_start"]) & (frame.index < bounds["row_end_exclusive"])]
    rows = rows[list(FEATURE_NAMES)].head(N_ROWS)
    assert len(rows) == N_ROWS
    return rows


@pytest.mark.parametrize("name", ["lr-0001", "rf-0001", "xgb-0001"])
def test_service_equals_direct_predict_proba(name, validation_rows):
    path = MODELS / f"{name}.joblib"
    if not path.is_file():
        pytest.skip(f"{path} not present")

    artifact = joblib.load(path)
    thresholds = Thresholds.model_validate(artifact["thresholds"])
    fraud_col = list(artifact["estimator"].classes_).index(1)

    settings = Settings(internal_api_token=TOKEN, model_artifact_path=path)
    with TestClient(create_app(settings), raise_server_exceptions=False) as client:
        assert client.get("/health").status_code == 200

        max_diff, tiers_checked = 0.0, 0
        for start in range(0, N_ROWS, CHUNK):
            chunk = validation_rows.iloc[start : start + CHUNK]
            body = {
                "feature_schema_version": FEATURE_SCHEMA_VERSION,
                "instances": [
                    {"transaction_id": f"ps-{idx}", "features": {k: float(v) for k, v in row.items()}}
                    for idx, row in chunk.iterrows()
                ],
            }
            response = client.post("/predict", json=body, headers=HEADERS)
            assert response.status_code == 200, response.text
            data = response.json()
            assert data["model_version"] == artifact["model_version"]
            assert data["thresholds"] == thresholds.model_dump()

            # Same chunk shape as the service saw, so BLAS/threading cannot change the last bit.
            direct = artifact["estimator"].predict_proba(chunk[list(artifact["feature_names"])])[:, fraud_col]
            for pred, p in zip(data["predictions"], direct, strict=True):
                max_diff = max(max_diff, abs(pred["fraud_probability"] - float(p)))
                assert pred["risk_tier"] == tier_for(float(p), thresholds).value
                tiers_checked += 1

    print(f"\n{name}: {tiers_checked} rows, max abs diff service vs direct = {max_diff!r}")
    assert max_diff <= TOLERANCE.get(name, 0.0)