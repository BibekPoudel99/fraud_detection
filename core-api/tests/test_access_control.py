"""Role matrix and route-registration security checks."""

import pytest
from sqlalchemy import select

from app.constants import RoleName
from app.deps import CurrentUser
from app.models import Role, User
from app.main import create_app


ROLE_USERS = {
    "customer": CurrentUser(
        id=10, email="customer@tests.local", role="customer"
    ),
    "analyst": CurrentUser(
        id=20, email="analyst@tests.local", role="fraud_analyst"
    ),
    "admin": CurrentUser(
        id=30, email="admin@tests.local", role="admin"
    ),
}


# Each case is exercised as anonymous, customer, analyst and admin.
# Expected statuses for authorized roles intentionally reflect the
# downstream handler response where a resource or file is invalid.
ACCESS_CASES = [
    {
        "name": "admin user management",
        "method": "GET",
        "path": "/admin/users",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 403,
            "admin": 200,
        },
    },
    {
        "name": "analyst predictions",
        "method": "GET",
        "path": "/analyst/predictions",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 200,
            "admin": 200,
        },
    },
    {
        "name": "customer transaction view",
        "method": "GET",
        "path": "/customer/transactions",
        "expected": {
            None: 401,
            "customer": 200,
            "analyst": 403,
            "admin": 403,
        },
    },
    {
        "name": "batch CSV upload",
        "method": "POST",
        "path": "/api/batch-uploads",
        "kwargs": {
            "files": {
                "file": ("invalid.txt", b"invalid", "text/plain")
            }
        },
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 415,
            "admin": 415,
        },
    },
    {
        "name": "review queue",
        "method": "GET",
        "path": "/api/reviews",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 200,
            "admin": 200,
        },
    },
    {
        "name": "review detail",
        "method": "GET",
        "path": "/api/reviews/999999",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 404,
            "admin": 404,
        },
    },
    {
        "name": "review decision",
        "method": "POST",
        "path": "/api/reviews/999999/decision",
        "kwargs": {"json": {"review_status": "CONFIRMED_FRAUD"}},
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 404,
            "admin": 404,
        },
    },
    {
        "name": "list investigation notes",
        "method": "GET",
        "path": "/api/reviews/999999/notes",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 404,
            "admin": 404,
        },
    },
    {
        "name": "add investigation note",
        "method": "POST",
        "path": "/api/reviews/999999/notes",
        "kwargs": {"json": {"body": "RBAC authorization test"}},
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 404,
            "admin": 404,
        },
    },
    {
        "name": "submit transaction",
        "method": "POST",
        "path": "/api/transactions",
        "kwargs": {
            "json": {
                "type": "TRANSFER",
                "amount": 100.0,
                "name_dest": "RBAC_TEST_DEST",
            }
        },
        "expected": {
            None: 401,
            "customer": 201,
            "analyst": 403,
            "admin": 201,
        },
    },
    {
        "name": "customer transaction history",
        "method": "GET",
        "path": "/api/transactions/mine",
        "expected": {
            None: 401,
            "customer": 200,
            "analyst": 403,
            "admin": 403,
        },
    },
    {
        "name": "prediction log",
        "method": "GET",
        "path": "/api/predictions",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 200,
            "admin": 200,
        },
    },
    {
        "name": "dashboard summary",
        "method": "GET",
        "path": "/api/dashboard/summary",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 200,
            "admin": 200,
        },
    },
    {
        "name": "report summary",
        "method": "GET",
        "path": "/api/reports/summary",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 200,
            "admin": 200,
        },
    },
    {
        "name": "CSV export",
        "method": "GET",
        "path": "/api/exports/predictions.csv",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 200,
            "admin": 200,
        },
    },
    {
        "name": "Excel export",
        "method": "GET",
        "path": "/api/exports/predictions.xlsx",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 200,
            "admin": 200,
        },
    },
    {
        "name": "model registry",
        "method": "GET",
        "path": "/api/models",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 200,
            "admin": 200,
        },
    },
    {
        "name": "model detail",
        "method": "GET",
        "path": "/api/models/missing-version",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 404,
            "admin": 404,
        },
    },
    {
        "name": "ETL run log",
        "method": "GET",
        "path": "/api/etl-runs",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 200,
            "admin": 200,
        },
    },
    {
        "name": "investigation note list",
        "method": "GET",
        "path": "/api/notes",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 200,
            "admin": 200,
        },
    },
    {
        "name": "investigation note create",
        "method": "POST",
        "path": "/api/notes",
        "kwargs": {
            "json": {
                "transaction_id": "missing-transaction",
                "body": "RBAC authorization test",
            }
        },
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 404,
            "admin": 404,
        },
    },
    {
        "name": "investigation note edit",
        "method": "PATCH",
        "path": "/api/notes/999999",
        "kwargs": {"json": {"body": "RBAC authorization test"}},
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 404,
            "admin": 404,
        },
    },
    {
        "name": "investigation note delete",
        "method": "DELETE",
        "path": "/api/notes/999999",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 404,
            "admin": 404,
        },
    },
    {
        "name": "watchlist list",
        "method": "GET",
        "path": "/api/watchlist",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 200,
            "admin": 200,
        },
    },
    {
        "name": "watchlist create",
        "method": "POST",
        "path": "/api/watchlist",
        "kwargs": {"json": {"account": "RBAC_ACCOUNT"}},
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 201,
            "admin": 201,
        },
    },
    {
        "name": "watchlist edit",
        "method": "PATCH",
        "path": "/api/watchlist/999999",
        "kwargs": {"json": {"status": "CLEARED"}},
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 404,
            "admin": 404,
        },
    },
    {
        "name": "watchlist delete",
        "method": "DELETE",
        "path": "/api/watchlist/999999",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 404,
            "admin": 404,
        },
    },
    {
        "name": "analyst dashboard page",
        "method": "GET",
        "path": "/analyst",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 200,
            "admin": 403,
        },
    },
    {
        "name": "shared dashboard page",
        "method": "GET",
        "path": "/dashboard",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 200,
            "admin": 200,
        },
    },
    {
        "name": "admin dashboard page",
        "method": "GET",
        "path": "/admin",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 403,
            "admin": 200,
        },
    },
    {
        "name": "prediction log page",
        "method": "GET",
        "path": "/analyst/predictions",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 200,
            "admin": 200,
        },
    },
    {
        "name": "review queue page",
        "method": "GET",
        "path": "/analyst/review",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 200,
            "admin": 200,
        },
    },
    {
        "name": "review detail page",
        "method": "GET",
        "path": "/analyst/review/999999",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 200,
            "admin": 200,
        },
    },
    {
        "name": "upload page",
        "method": "GET",
        "path": "/upload",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 200,
            "admin": 200,
        },
    },
    {
        "name": "reports page",
        "method": "GET",
        "path": "/reports",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 403,
            "admin": 200,
        },
    },
    {
        "name": "models page",
        "method": "GET",
        "path": "/models",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 200,
            "admin": 200,
        },
    },
    {
        "name": "notes page",
        "method": "GET",
        "path": "/notes",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 200,
            "admin": 200,
        },
    },
    {
        "name": "watchlist page",
        "method": "GET",
        "path": "/watchlist",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 200,
            "admin": 200,
        },
    },
    {
        "name": "customer page",
        "method": "GET",
        "path": "/customer",
        "expected": {
            None: 401,
            "customer": 200,
            "analyst": 403,
            "admin": 403,
        },
    },
    {
        "name": "admin user management page",
        "method": "GET",
        "path": "/admin/user-management",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 403,
            "admin": 200,
        },
    },
]


@pytest.mark.anyio
@pytest.mark.parametrize(
    "case",
    ACCESS_CASES,
    ids=lambda case: case["name"],
)
@pytest.mark.parametrize(
    "user_role",
    [None, "customer", "analyst", "admin"],
)
async def test_role_access_matrix(make_client, db_session, case, user_role):
    user = ROLE_USERS.get(user_role)
    kwargs = case.get("kwargs", {})

    # Successful transaction submissions require a persisted owner user.
    if case["name"] == "submit transaction" and user_role in {
        "customer",
        "admin",
    }:
        role_name = RoleName(user.role)
        role = await db_session.scalar(
            select(Role).where(Role.name == role_name.value)
        )

        if role is None:
            role = Role(name=role_name.value)
            db_session.add(role)
            await db_session.flush()

        db_user = User(
            email=f"rbac-{user_role}@tests.local",
            password_hash="test-only-password-hash",
            role_id=role.id,
        )
        db_session.add(db_user)
        await db_session.flush()

        user = CurrentUser(
            id=db_user.id,
            email=db_user.email,
            role=role_name.value,
        )
    if case["name"] == "watchlist create" and user_role in {
        "analyst",
        "admin",
    }:
        role_name = RoleName(user.role)
        role = await db_session.scalar(
            select(Role).where(Role.name == role_name.value)
        )
        if role is None:
            role = Role(name=role_name.value)
            db_session.add(role)
            await db_session.flush()
        db_user = User(
            email=f"rbac-watchlist-{user_role}@tests.local",
            password_hash="test-only-password-hash",
            role_id=role.id,
        )
        db_session.add(db_user)
        await db_session.flush()
        user = CurrentUser(
            id=db_user.id,
            email=db_user.email,
            role=role_name.value,
        )

    async with make_client(user) as client:
        response = await client.request(
            case["method"],
            case["path"],
            **kwargs,
        )

    expected_status = case["expected"][user_role]

    assert response.status_code == expected_status, (
        f"{case['name']} with role {user_role!r}: "
        f"expected {expected_status}, got {response.status_code}. "
        f"Response: {response.text}"
    )


@pytest.mark.anyio
@pytest.mark.parametrize(
    "user_role",
    ["customer", "analyst", "admin"],
)
async def test_whoami_requires_authentication_but_accepts_all_roles(
    make_client,
    user_role,
):
    async with make_client(ROLE_USERS[user_role]) as client:
        response = await client.get("/whoami")

    assert response.status_code == 200
    assert response.json()["role"] == ROLE_USERS[user_role].role


@pytest.mark.anyio
async def test_whoami_rejects_anonymous_user(make_client):
    async with make_client() as client:
        response = await client.get("/whoami")

    assert response.status_code == 401


@pytest.mark.anyio
async def test_dashboard_mock_feed_is_loaded_only_when_opted_in(make_client):
    async with make_client(ROLE_USERS["analyst"]) as client:
        live_dashboard = await client.get("/dashboard")
        mock_dashboard = await client.get("/dashboard?mock=1")
        other_query = await client.get("/dashboard?mock=true")

    assert live_dashboard.status_code == 200
    assert '/static/js/dev_feed.js' not in live_dashboard.text
    assert mock_dashboard.status_code == 200
    assert '/static/js/dev_feed.js' in mock_dashboard.text
    assert other_query.status_code == 200
    assert '/static/js/dev_feed.js' not in other_query.text


def _registered_api_routes(routes):
    """Yield API routes recursively, including included routers."""
    from fastapi.routing import APIRoute

    for route in routes:
        if isinstance(route, APIRoute):
            yield route
        elif hasattr(route, "routes"):
            yield from _registered_api_routes(route.routes)
        elif hasattr(route, "original_router"):
            yield from _registered_api_routes(route.original_router.routes)


def test_every_non_public_api_route_has_an_access_control_boundary():
    app = create_app()

    # Explicit public allowlist. Keep this list narrow and intentional.
    public_exact_paths = {
        "/",
        "/health",
        "/docs",
        "/openapi.json",
        "/redoc",
        "/docs/oauth2-redirect",
        "/login",
        "/register",
    }

    public_prefixes = (
        "/auth/",
        "/static/",
    )

    # Internal worker routes must authenticate with the internal token.
    internal_prefixes = ("/internal/",)

    unprotected = []

    for route in _registered_api_routes(app.routes):
        path = route.path

        if path in public_exact_paths:
            continue

        if any(path.startswith(prefix) for prefix in public_prefixes):
            continue

        if any(path.startswith(prefix) for prefix in internal_prefixes):
            headers = {
                parameter.alias
                for parameter in route.dependant.header_params
            }

            if "X-Internal-Token" not in headers:
                unprotected.append(
                    (path, "missing X-Internal-Token")
                )
            continue

        dependency_names = set()

        def collect(dependant):
            call = dependant.call

            if call is not None:
                dependency_names.add(
                    getattr(call, "__name__", type(call).__name__)
                )

            for child in dependant.dependencies:
                collect(child)

        collect(route.dependant)

        if "require_user" not in dependency_names:
            unprotected.append(
                (path, "missing require_user dependency")
            )

    assert unprotected == [], (
        "Routes missing an explicit access-control boundary: "
        f"{unprotected}"
    )
