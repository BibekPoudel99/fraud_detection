"""POST /predict: success, tiers, auth, validation, 409 and 503 behaviour (API_CONTRACT 4-7, 13)."""

import json

import pytest
from fastapi.testclient import TestClient

from inference_helpers import HEADERS, TOKEN, request_body, valid_features
from inference_app.config import Settings
from inference_app.main import create_app
from shared.features import FEATURE_NAMES, FEATURE_SCHEMA_VERSION


def post(client, body, headers=HEADERS):
    return client.post("/predict", json=body, headers=headers)


def test_predict_ok_single(client):
    r = post(client, request_body(("ps-1", valid_features(log_amount=2.0))))
    assert r.status_code == 200
    data = r.json()
    assert data["model_version"] == "test-0001"
    assert data["feature_schema_version"] == FEATURE_SCHEMA_VERSION
    assert data["thresholds"] == {"review": 0.30, "high_risk": 0.80}
    assert data["inference_ms"] >= 0
    (pred,) = data["predictions"]
    assert pred["transaction_id"] == "ps-1"
    assert 0.0 <= pred["fraud_probability"] <= 1.0
    assert pred["risk_tier"] in {"APPROVE", "REVIEW", "HIGH_RISK"}


def test_predict_keeps_request_order_and_ids(client):
    ids = ["ps-9", "ps-2", "ps-7"]
    r = post(client, request_body(*[(i, valid_features(log_amount=float(n))) for n, i in enumerate(ids)]))
    assert [p["transaction_id"] for p in r.json()["predictions"]] == ids


def test_predict_is_idempotent(client):
    body = request_body(("ps-1", valid_features(log_amount=1.5)), ("ps-2", valid_features(log_amount=-1.5)))
    first, second = post(client, body).json(), post(client, body).json()
    first.pop("inference_ms"), second.pop("inference_ms")
    assert first == second


def test_feature_key_order_in_request_does_not_matter(client):
    forward = valid_features(log_amount=1.0, type_is_transfer=1.0)
    reverse = dict(reversed(list(forward.items())))
    a = post(client, request_body(("ps-1", forward))).json()["predictions"]
    b = post(client, request_body(("ps-1", reverse))).json()["predictions"]
    assert a == b


@pytest.mark.parametrize(
    "p, tier",
    [(0.0, "APPROVE"), (0.29999999, "APPROVE"), (0.30, "REVIEW"), (0.79999999, "REVIEW"), (0.80, "HIGH_RISK"), (1.0, "HIGH_RISK")],
)
def test_tier_boundaries(fake_client, p, tier):
    r = post(fake_client, request_body(("ps-1", valid_features(log_amount=p))))
    (pred,) = r.json()["predictions"]
    assert pred["fraud_probability"] == p
    assert pred["risk_tier"] == tier


def test_probability_rounding_guard(fake_client):
    # A score a hair above 1 (float noise) is clamped instead of becoming a 500.
    r = post(fake_client, request_body(("ps-1", valid_features(log_amount=1.0 + 2e-16))))
    assert r.status_code == 200
    assert r.json()["predictions"][0]["fraud_probability"] == 1.0


# ---------------------------------------------------------------- auth (401)

def test_401_without_token(client):
    r = post(client, request_body(("ps-1", valid_features())), headers={})
    assert r.status_code == 401
    assert r.json()["code"] == "UNAUTHORIZED"


def test_401_wrong_token(client):
    r = post(client, request_body(("ps-1", valid_features())), headers={"X-Internal-Token": "x" * 32})
    assert r.status_code == 401


def test_401_non_ascii_token_does_not_crash(client):
    r = client.post(
        "/predict",
        content=json.dumps(request_body(("ps-1", valid_features()))),
        headers={"X-Internal-Token": "tökén".encode("utf-8"), "Content-Type": "application/json"},
    )
    assert r.status_code == 401


def test_401_comes_before_422(client):
    # Invalid body AND no token: the token is checked first.
    r = client.post("/predict", json={"nonsense": True})
    assert r.status_code == 401


def test_health_needs_no_token_but_predict_does(client):
    assert client.get("/health").status_code == 200
    assert client.post("/predict", json=request_body(("a", valid_features()))).status_code == 401


# ------------------------------------------------------------ validation (422)

def test_422_label_field_on_instance(client):
    body = request_body(("ps-1", valid_features()))
    body["instances"][0]["isFraud"] = 1
    assert post(client, body).status_code == 422


def test_422_label_field_at_top_level(client):
    body = request_body(("ps-1", valid_features()))
    body["isFraud"] = 1
    assert post(client, body).status_code == 422


def test_422_nan_value(client):
    raw = json.dumps(request_body(("ps-1", valid_features(log_amount=float("nan")))))  # emits NaN
    assert "NaN" in raw
    r = client.post("/predict", content=raw, headers={**HEADERS, "Content-Type": "application/json"})
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail and all(set(item) == {"type", "loc", "msg"} for item in detail)  # no echoed input


def test_422_does_not_echo_request_values(client):
    r = post(client, request_body(("ps-1", valid_features(log_amount="secret-looking-value"))))
    assert r.status_code == 422
    assert "secret-looking-value" not in r.text


def test_422_malformed_json(client):
    r = client.post("/predict", content="{not json", headers={**HEADERS, "Content-Type": "application/json"})
    assert r.status_code == 422


def test_422_string_number(client):
    r = post(client, request_body(("ps-1", valid_features(log_amount="5"))))
    assert r.status_code == 422


def test_422_duplicate_ids(client):
    r = post(client, request_body(("ps-1", valid_features()), ("ps-1", valid_features())))
    assert r.status_code == 422


def test_422_empty_instances(client):
    assert post(client, request_body()).status_code == 422


def test_instance_cap_is_500(client):
    many = lambda n: request_body(*[(f"ps-{i}", valid_features()) for i in range(n)])  # noqa: E731
    assert post(client, many(501)).status_code == 422
    r = post(client, many(500))
    assert r.status_code == 200
    assert len(r.json()["predictions"]) == 500


def test_422_bad_transaction_id(client):
    assert post(client, request_body(("has space", valid_features()))).status_code == 422


def test_422_bad_version_format(client):
    assert post(client, request_body(("ps-1", valid_features()), version="v1")).status_code == 422


# -------------------------------------------------------------------- 409

def test_409_schema_version_mismatch(client):
    r = post(client, request_body(("ps-1", valid_features()), version="0.2.0"))
    assert r.status_code == 409
    body = r.json()
    assert body["code"] == "FEATURE_SCHEMA_MISMATCH"
    assert body["expected_feature_schema_version"] == FEATURE_SCHEMA_VERSION


def test_409_missing_feature(client):
    feats = valid_features()
    del feats["log_amount"]
    r = post(client, request_body(("ps-1", feats)))
    assert r.status_code == 409
    body = r.json()
    assert body["missing_features"] == ["log_amount"]
    assert "unexpected_features" in body and body["unexpected_features"] == []


def test_409_unexpected_feature_including_label_name(client):
    feats = valid_features()
    feats["isFraud"] = 1.0
    r = post(client, request_body(("ps-1", feats)))
    assert r.status_code == 409
    assert r.json()["unexpected_features"] == ["isFraud"]


def test_409_names_first_offending_transaction(client):
    bad = valid_features()
    del bad["orig_drained"]
    r = post(client, request_body(("ps-ok", valid_features()), ("ps-bad", bad), ("ps-bad2", bad)))
    assert r.status_code == 409
    assert "ps-bad" in r.json()["message"] and "ps-bad2" not in r.json()["message"]


def test_409_renamed_feature_is_not_silently_scored(client):
    feats = valid_features()
    feats["log_amount_renamed"] = feats.pop("log_amount")
    r = post(client, request_body(("ps-1", feats)))
    assert r.status_code == 409
    assert r.json()["missing_features"] == ["log_amount"]
    assert r.json()["unexpected_features"] == ["log_amount_renamed"]


# ------------------------------------------------------------ 503 and 500

def test_503_predict_when_model_not_loaded(tmp_path):
    settings = Settings(internal_api_token=TOKEN, model_artifact_path=tmp_path / "missing.joblib")
    with TestClient(create_app(settings), raise_server_exceptions=False) as c:
        r = post(c, request_body(("ps-1", valid_features())))
    assert r.status_code == 503
    assert r.json()["code"] == "MODEL_NOT_LOADED"


def test_500_body_matches_contract_and_hides_details(client):
    class Boom:
        classes_ = [0, 1]

        def predict_proba(self, frame):
            raise RuntimeError("secret internal detail")

    import dataclasses

    state = client.app.state
    state.model = dataclasses.replace(state.model, estimator=Boom())
    r = post(client, request_body(("ps-1", valid_features())))
    assert r.status_code == 500
    assert r.json() == {"code": "INTERNAL_ERROR", "message": "Internal error."}
    assert "secret" not in r.text


def test_all_feature_names_are_accepted(client):
    # Guards the happy path against FEATURE_NAMES drifting from what the test helper sends.
    assert set(valid_features()) == set(FEATURE_NAMES)