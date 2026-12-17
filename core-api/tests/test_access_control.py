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
        "name": "model log list",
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
        "name": "model log detail",
        "method": "GET",
        "path": "/api/models/nonexistent-model-version",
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
        "name": "admin user detail",
        "method": "GET",
        "path": "/admin/users/999999",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 403,
            "admin": 404,
        },
    },
    {
        "name": "create admin user",
        "method": "POST",
        "path": "/admin/users",
        "kwargs": {
            "json": {
                "email": "rbac-created-user@tests.local",
                "password": "test-only-password-123",
                "role": "customer",
            }
        },
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 403,
            "admin": 201,
        },
    },
    {
        "name": "update admin user",
        "method": "PATCH",
        "path": "/admin/users/999999",
        "kwargs": {"json": {"is_active": False}},
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 403,
            "admin": 404,
        },
    },
    {
        "name": "delete admin user",
        "method": "DELETE",
        "path": "/admin/users/999999",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 403,
            "admin": 404,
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
        "name": "CSV predictions export",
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
        "name": "XLSX predictions export",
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
        "name": "NEPSE activity",
        "method": "GET",
        "path": "/api/nepse/activity",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 200,
            "admin": 200,
        },
    },
    {
        "name": "NEPSE summary",
        "method": "GET",
        "path": "/api/nepse/summary",
        "expected": {
            None: 401,
            "customer": 403,
            "analyst": 200,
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

    # The admin-create case needs its target role in the disposable test DB.
    if case["name"] == "create admin user" and user_role == "admin":
        role = await db_session.scalar(
            select(Role).where(Role.name == RoleName.CUSTOMER.value)
        )
        if role is None:
            db_session.add(Role(name=RoleName.CUSTOMER.value))
            await db_session.flush()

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



# ---------------------------------------------------------------------------
# Exhaustive registered-route authorization policy (B10)
# ---------------------------------------------------------------------------

PUBLIC_HTTP_ROUTES = {
    ("GET", "/health"),
    ("POST", "/auth/register"),
    ("POST", "/auth/login"),
    ("POST", "/auth/logout"),
}

INTERNAL_HTTP_ROUTES = {
    ("POST", "/internal/predictions"),
    ("POST", "/internal/nepse/analysis"),
}

AUTHENTICATED_HTTP_ROUTES = {
    ("GET", "/whoami"),
}

# These are exact allowed-role policies, not merely authentication checks.
PROTECTED_HTTP_ROUTES = {
    ("GET", "/analyst/predictions"): {"admin", "fraud_analyst"},
    ("GET", "/customer/transactions"): {"customer"},

    ("POST", "/api/transactions"): {"admin", "customer"},
    ("GET", "/api/transactions/mine"): {"customer"},

    ("GET", "/api/reviews"): {"admin", "fraud_analyst"},
    ("GET", "/api/reviews/{prediction_id}"): {"admin", "fraud_analyst"},
    ("POST", "/api/reviews/{prediction_id}/decision"): {
        "admin", "fraud_analyst"
    },
    ("GET", "/api/reviews/{prediction_id}/notes"): {
        "admin", "fraud_analyst"
    },
    ("POST", "/api/reviews/{prediction_id}/notes"): {
        "admin", "fraud_analyst"
    },

    ("GET", "/api/predictions"): {"admin", "fraud_analyst"},
    ("GET", "/api/dashboard/summary"): {"admin", "fraud_analyst"},
    ("GET", "/api/reports/summary"): {"admin", "fraud_analyst"},

    ("GET", "/api/models"): {"admin", "fraud_analyst"},
    ("GET", "/api/models/{version}"): {"admin", "fraud_analyst"},
    ("GET", "/api/etl-runs"): {"admin", "fraud_analyst"},

    ("GET", "/api/nepse/activity"): {"admin", "fraud_analyst"},
    ("GET", "/api/nepse/summary"): {"admin", "fraud_analyst"},

    ("POST", "/api/batch-uploads"): {"admin", "fraud_analyst"},

    ("GET", "/api/exports/predictions.csv"): {
        "admin", "fraud_analyst"
    },
    ("GET", "/api/exports/predictions.xlsx"): {
        "admin", "fraud_analyst"
    },

    ("GET", "/admin/users"): {"admin"},
    ("POST", "/admin/users"): {"admin"},
    ("GET", "/admin/users/{user_id}"): {"admin"},
    ("PATCH", "/admin/users/{user_id}"): {"admin"},
    ("DELETE", "/admin/users/{user_id}"): {"admin"},
}

EXPECTED_WEBSOCKET_PATHS = {
    "/ws/predictions",
}

EXPECTED_HTTP_ROUTES = (
    PUBLIC_HTTP_ROUTES
    | INTERNAL_HTTP_ROUTES
    | AUTHENTICATED_HTTP_ROUTES
    | set(PROTECTED_HTTP_ROUTES)
)


def _registered_websocket_routes(routes):
    """Yield registered WebSocket routes recursively."""
    from starlette.routing import WebSocketRoute

    for route in routes:
        if isinstance(route, WebSocketRoute):
            yield route
        elif hasattr(route, "routes"):
            yield from _registered_websocket_routes(route.routes)
        elif hasattr(route, "original_router"):
            yield from _registered_websocket_routes(
                route.original_router.routes
            )


def _dependency_calls(route):
    """Collect dependency callables, including nested dependencies."""
    calls = []

    def collect(dependant):
        if dependant.call is not None:
            calls.append(dependant.call)

        for child in dependant.dependencies:
            collect(child)

    collect(route.dependant)
    return calls


def _role_policy_from_dependency(call):
    """Read the allowed-role closure created by require_role()."""
    import inspect

    if getattr(call, "__name__", "") != "dependency":
        return None

    try:
        nonlocals = inspect.getclosurevars(call).nonlocals
    except (TypeError, ValueError):
        return None

    allowed = nonlocals.get("allowed")

    if isinstance(allowed, (set, frozenset)):
        return frozenset(allowed)

    return None


def test_registered_http_routes_match_complete_security_inventory():
    app = create_app()

    actual = {
        (method, route.path)
        for route in _registered_api_routes(app.routes)
        for method in (route.methods or set())
    }

    missing_policy = sorted(actual - EXPECTED_HTTP_ROUTES)
    stale_policy = sorted(EXPECTED_HTTP_ROUTES - actual)

    assert not missing_policy and not stale_policy, (
        "HTTP route inventory and security policy differ. "
        f"Routes missing policies: {missing_policy}; "
        f"policies without registered routes: {stale_policy}"
    )

    assert len(actual) == 32, (
        f"Expected 32 registered HTTP operations, found {len(actual)}"
    )


def test_every_protected_route_has_its_exact_role_policy():
    app = create_app()
    routes = {
        (method, route.path): route
        for route in _registered_api_routes(app.routes)
        for method in (route.methods or set())
    }

    for route_key, expected_roles in PROTECTED_HTTP_ROUTES.items():
        route = routes[route_key]
        calls = _dependency_calls(route)

        assert any(
            getattr(call, "__name__", "") == "require_user"
            for call in calls
        ), f"{route_key} does not require an authenticated user"

        actual_role_policies = {
            policy
            for call in calls
            if (policy := _role_policy_from_dependency(call)) is not None
        }

        assert actual_role_policies == {frozenset(expected_roles)}, (
            f"{route_key} role policy mismatch. "
            f"Expected {sorted(expected_roles)}, "
            f"found {[sorted(item) for item in actual_role_policies]}"
        )


def test_whoami_requires_authentication_without_restricting_roles():
    app = create_app()
    route = next(
        route
        for route in _registered_api_routes(app.routes)
        if route.path == "/whoami" and "GET" in (route.methods or set())
    )

    calls = _dependency_calls(route)

    assert any(
        getattr(call, "__name__", "") == "require_user"
        for call in calls
    )

    assert not any(
        _role_policy_from_dependency(call) is not None
        for call in calls
    ), "/whoami should accept every authenticated application role"


def test_internal_routes_require_internal_token_header():
    app = create_app()
    routes = {
        (method, route.path): route
        for route in _registered_api_routes(app.routes)
        for method in (route.methods or set())
    }

    for route_key in INTERNAL_HTTP_ROUTES:
        route = routes[route_key]
        header_aliases = {
            parameter.alias
            for parameter in route.dependant.header_params
        }

        assert "X-Internal-Token" in header_aliases, (
            f"{route_key} is missing its X-Internal-Token header"
        )


def test_registered_websocket_inventory_and_role_policy_are_complete():
    from app.ws import ALLOWED_ROLES

    app = create_app()

    actual_paths = {
        route.path
        for route in _registered_websocket_routes(app.routes)
    }

    assert actual_paths == EXPECTED_WEBSOCKET_PATHS, (
        "WebSocket route inventory changed. "
        f"Expected {sorted(EXPECTED_WEBSOCKET_PATHS)}, "
        f"found {sorted(actual_paths)}"
    )

    assert ALLOWED_ROLES == {"admin", "fraud_analyst"}, (
        "Prediction WebSocket must be restricted to Admin and "
        "Fraud Analyst roles"
    )
