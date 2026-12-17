from datetime import date, datetime, timezone

import pytest

from app.deps import CurrentUser
from app.models.nepse import NepseAnomalyFlag, NepseFloorsheetEvent


@pytest.fixture
async def nepse_rows(db_session):
    timestamp = datetime(2026, 12, 13, 10, 15, tzinfo=timezone.utc)

    events = [
        NepseFloorsheetEvent(
            event_id="b8-test-event-1",
            data_source="synthetic_demo",
            contract_id="B8-001",
            symbol="NABIL",
            buyer_broker=45,
            seller_broker=12,
            quantity=100,
            rate=500.0,
            amount=50000.0,
            business_date=date(2026, 12, 13),
            event_timestamp=timestamp,
            raw_payload={"fixture": True},
        ),
        NepseFloorsheetEvent(
            event_id="b8-test-event-2",
            data_source="synthetic_demo",
            contract_id="B8-002",
            symbol="NABIL",
            buyer_broker=12,
            seller_broker=45,
            quantity=120,
            rate=502.0,
            amount=60240.0,
            business_date=date(2026, 12, 13),
            event_timestamp=timestamp.replace(minute=16),
            raw_payload={"fixture": True},
        ),
        NepseFloorsheetEvent(
            event_id="b8-test-event-3",
            data_source="nepse_live",
            contract_id="B8-003",
            symbol="NICA",
            buyer_broker=31,
            seller_broker=12,
            quantity=90,
            rate=501.0,
            amount=45090.0,
            business_date=date(2026, 12, 13),
            event_timestamp=timestamp.replace(minute=17),
            raw_payload={"fixture": True},
        ),
    ]

    db_session.add_all(events)
    await db_session.flush()

    db_session.add_all(
        [
            NepseAnomalyFlag(
                event_id="b8-test-event-1",
                is_anomaly=True,
                anomaly_reasons=["unusual_quantity"],
                z_scores={"quantity": 3.4},
                baseline_count={"quantity": 4},
                detection_method="rolling_zscore_and_rules",
            ),
            NepseAnomalyFlag(
                event_id="b8-test-event-2",
                is_anomaly=False,
                anomaly_reasons=[],
                z_scores={"quantity": 0.2},
                baseline_count={"quantity": 5},
                detection_method="rolling_zscore_and_rules",
            ),
            NepseAnomalyFlag(
                event_id="b8-test-event-3",
                is_anomaly=True,
                anomaly_reasons=["unusual_amount"],
                z_scores={"amount": 3.2},
                baseline_count={"amount": 4},
                detection_method="rolling_zscore_and_rules",
            ),
        ]
    )
    await db_session.commit()


@pytest.mark.anyio
async def test_nepse_activity_lists_records_and_origin(
    make_client, nepse_rows
):
    analyst = CurrentUser(id=1, email="analyst@example.com", role="fraud_analyst")

    async with make_client(analyst) as client:
        response = await client.get("/api/nepse/activity")

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3
    assert len(body["items"]) == 3
    assert body["items"][0]["event_id"] == "b8-test-event-3"
    assert body["items"][0]["data_origin"] == "nepse_live"
    assert body["items"][0]["flag_type"] == "ANOMALY"
    assert "raw_payload" not in body["items"][0]


@pytest.mark.anyio
async def test_nepse_activity_symbol_and_flag_filters(
    make_client, nepse_rows
):
    analyst = CurrentUser(id=2, email="analyst2@example.com", role="fraud_analyst")

    async with make_client(analyst) as client:
        response = await client.get(
            "/api/nepse/activity",
            params={"symbol": "nabil", "flag_type": "ANOMALY"},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["symbol"] == "NABIL"
    assert body["items"][0]["flag_type"] == "ANOMALY"


@pytest.mark.anyio
async def test_nepse_activity_pagination(make_client, nepse_rows):
    admin = CurrentUser(id=3, email="admin@example.com", role="admin")

    async with make_client(admin) as client:
        response = await client.get(
            "/api/nepse/activity",
            params={"page": 2, "page_size": 2},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3
    assert body["page"] == 2
    assert len(body["items"]) == 1


@pytest.mark.anyio
async def test_nepse_summary_counts_flags(make_client, nepse_rows):
    analyst = CurrentUser(id=4, email="analyst3@example.com", role="fraud_analyst")

    async with make_client(analyst) as client:
        response = await client.get(
            "/api/nepse/summary",
            params={"symbol": "NABIL"},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert body["counts_by_flag_type"] == {
        "ANOMALY": 1,
        "NO_ANOMALY": 1,
    }


@pytest.mark.anyio
async def test_nepse_invalid_filters_return_422(make_client):
    analyst = CurrentUser(id=5, email="analyst4@example.com", role="fraud_analyst")

    async with make_client(analyst) as client:
        bad_flag = await client.get(
            "/api/nepse/activity",
            params={"flag_type": "INVALID"},
        )
        bad_range = await client.get(
            "/api/nepse/activity",
            params={
                "date_from": "2026-12-14T00:00:00Z",
                "date_to": "2026-12-13T00:00:00Z",
            },
        )

    assert bad_flag.status_code == 422
    assert bad_range.status_code == 422


@pytest.mark.anyio
async def test_nepse_customer_is_forbidden(make_client):
    customer = CurrentUser(id=6, email="customer@example.com", role="customer")

    async with make_client(customer) as client:
        activity = await client.get("/api/nepse/activity")
        summary = await client.get("/api/nepse/summary")

    assert activity.status_code == 403
    assert summary.status_code == 403


@pytest.mark.anyio
async def test_nepse_anonymous_is_unauthorized(make_client):
    async with make_client(None) as client:
        activity = await client.get("/api/nepse/activity")
        summary = await client.get("/api/nepse/summary")

    assert activity.status_code == 401
    assert summary.status_code == 401


@pytest.mark.anyio
async def test_nepse_activity_date_range_filter(make_client, nepse_rows):
    analyst = CurrentUser(
        id=7, email="date-filter@example.com", role="fraud_analyst"
    )

    async with make_client(analyst) as client:
        response = await client.get(
            "/api/nepse/activity",
            params={
                "date_from": "2026-12-13T10:16:00+00:00",
                "date_to": "2026-12-13T10:18:00+00:00",
            },
        )

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert {item["event_id"] for item in body["items"]} == {
        "b8-test-event-2",
        "b8-test-event-3",
    }


@pytest.mark.anyio
async def test_nepse_summary_date_range_filter(make_client, nepse_rows):
    analyst = CurrentUser(
        id=8, email="summary-date@example.com", role="fraud_analyst"
    )

    async with make_client(analyst) as client:
        response = await client.get(
            "/api/nepse/summary",
            params={
                "date_from": "2026-12-13T10:16:00+00:00",
                "date_to": "2026-12-13T10:18:00+00:00",
            },
        )

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert body["counts_by_flag_type"] == {
        "ANOMALY": 1,
        "NO_ANOMALY": 1,
    }


@pytest.mark.anyio
async def test_nepse_rejects_timezone_naive_dates(make_client):
    analyst = CurrentUser(
        id=9, email="naive-date@example.com", role="fraud_analyst"
    )

    async with make_client(analyst) as client:
        activity = await client.get(
            "/api/nepse/activity",
            params={"date_from": "2026-12-13T10:15:00"},
        )
        summary = await client.get(
            "/api/nepse/summary",
            params={"date_to": "2026-12-13T10:15:00"},
        )

    assert activity.status_code == 422
    assert summary.status_code == 422


@pytest.mark.anyio
async def test_nepse_empty_activity_and_summary(make_client, nepse_rows):
    analyst = CurrentUser(
        id=10, email="empty-result@example.com", role="fraud_analyst"
    )

    async with make_client(analyst) as client:
        activity = await client.get(
            "/api/nepse/activity",
            params={
                "date_from": "2026-12-14T00:00:00+00:00",
                "date_to": "2026-12-14T23:59:59+00:00",
            },
        )
        summary = await client.get(
            "/api/nepse/summary",
            params={
                "date_from": "2026-12-14T00:00:00+00:00",
                "date_to": "2026-12-14T23:59:59+00:00",
            },
        )

    assert activity.status_code == 200
    assert activity.json()["items"] == []
    assert activity.json()["total"] == 0

    assert summary.status_code == 200
    assert summary.json()["total"] == 0
    assert summary.json()["counts_by_flag_type"] == {
        "ANOMALY": 0,
        "NO_ANOMALY": 0,
    }
