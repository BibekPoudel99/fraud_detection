"""require_role: 401 without a session, 403 for the wrong role, 200 for an allowed role, and the
HTML-versus-JSON handling of 401. Uses a tiny app, so no database or Redis is involved."""

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.constants import RoleName
from app.deps import CurrentUser, require_role
from app.errors import register_exception_handlers


def make_client(user: CurrentUser | None) -> TestClient:
    app = FastAPI()
    register_exception_handlers(app)

    @app.middleware("http")
    async def set_user(request, call_next):  # stands in for Member B's session middleware
        request.state.user = user
        return await call_next(request)

    @app.get("/admin-only")
    def admin_only(u: CurrentUser = Depends(require_role(RoleName.ADMIN))):
        return {"id": u.id}

    @app.get("/staff")
    def staff(_: CurrentUser = Depends(require_role(RoleName.ADMIN, RoleName.FRAUD_ANALYST))):
        return {"ok": True}

    return TestClient(app)


def user(role: RoleName) -> CurrentUser:
    return CurrentUser(id=1, email="a@fraudmon.dev", role=role.value)


def test_no_session_json_gets_401():
    r = make_client(None).get("/admin-only", headers={"accept": "application/json"})
    assert r.status_code == 401


def test_no_session_html_redirects_to_login():
    r = make_client(None).get(
        "/admin-only", headers={"accept": "text/html"}, follow_redirects=False
    )
    assert r.status_code == 303
    assert r.headers["location"] == "/login"


def test_wrong_role_gets_403_even_for_html():
    r = make_client(user(RoleName.CUSTOMER)).get(
        "/admin-only", headers={"accept": "text/html"}, follow_redirects=False
    )
    assert r.status_code == 403


def test_allowed_role_gets_200():
    assert make_client(user(RoleName.ADMIN)).get("/admin-only").status_code == 200


def test_any_listed_role_is_allowed():
    assert make_client(user(RoleName.FRAUD_ANALYST)).get("/staff").status_code == 200
    assert make_client(user(RoleName.CUSTOMER)).get("/staff").status_code == 403


def test_require_role_needs_a_role():
    with pytest.raises(ValueError):
        require_role()
