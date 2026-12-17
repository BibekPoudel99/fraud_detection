"""Role-protected server-rendered application pages."""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse

from app.constants import RoleName
from app.deps import CurrentUser, get_current_user, require_role
from app.templating import render


router = APIRouter(tags=["pages"])
ANALYST_ROLES = (RoleName.ADMIN, RoleName.FRAUD_ANALYST)


def _home_path(role: str) -> str:
    return {
        RoleName.ADMIN.value: "/admin",
        RoleName.FRAUD_ANALYST.value: "/analyst",
        RoleName.CUSTOMER.value: "/customer",
    }.get(role, "/login")


def _render_page(
    request: Request,
    template: str,
    user: CurrentUser,
    context: dict | None = None,
):
    template_context = {"current_user": user}
    template_context.update(context or {})
    return render(request, template, template_context)


@router.get("/", include_in_schema=False)
async def home(user: CurrentUser | None = Depends(get_current_user)):
    return RedirectResponse(
        _home_path(user.role) if user is not None else "/login",
        status_code=303,
    )


@router.get("/login", include_in_schema=False)
async def login_page(request: Request):
    return render(request, "login.html")


@router.get("/register", include_in_schema=False)
async def register_page(request: Request):
    return render(request, "register.html")


@router.get("/admin", include_in_schema=False)
async def admin_dashboard(
    request: Request,
    user: CurrentUser = Depends(require_role(RoleName.ADMIN)),
):
    return _render_page(
        request,
        "dashboard.html",
        user,
        {"mock_feed": request.query_params.get("mock") == "1"},
    )


@router.get("/analyst", include_in_schema=False)
async def analyst_dashboard(
    request: Request,
    user: CurrentUser = Depends(require_role(RoleName.FRAUD_ANALYST)),
):
    return _render_page(
        request,
        "dashboard.html",
        user,
        {"mock_feed": request.query_params.get("mock") == "1"},
    )


@router.get("/dashboard", include_in_schema=False)
async def dashboard(
    request: Request,
    user: CurrentUser = Depends(require_role(*ANALYST_ROLES)),
):
    return _render_page(
        request,
        "dashboard.html",
        user,
        {"mock_feed": request.query_params.get("mock") == "1"},
    )


@router.get("/analyst/predictions", include_in_schema=False)
async def predictions_page(
    request: Request,
    user: CurrentUser = Depends(require_role(*ANALYST_ROLES)),
):
    return _render_page(request, "predictions.html", user)


@router.get("/analyst/review", include_in_schema=False)
async def review_queue_page(
    request: Request,
    user: CurrentUser = Depends(require_role(*ANALYST_ROLES)),
):
    return _render_page(request, "review_queue.html", user)


@router.get("/analyst/review/{prediction_id}", include_in_schema=False)
async def review_detail_page(
    prediction_id: int,
    request: Request,
    user: CurrentUser = Depends(require_role(*ANALYST_ROLES)),
):
    return _render_page(
        request, "review_detail.html", user, {"prediction_id": prediction_id}
    )


@router.get("/upload", include_in_schema=False)
async def upload_page(
    request: Request,
    user: CurrentUser = Depends(require_role(*ANALYST_ROLES)),
):
    return _render_page(request, "upload.html", user)


@router.get("/reports", include_in_schema=False)
async def reports_page(
    request: Request,
    user: CurrentUser = Depends(require_role(RoleName.ADMIN)),
):
    return _render_page(request, "reports.html", user)


@router.get("/models", include_in_schema=False)
async def models_page(
    request: Request,
    user: CurrentUser = Depends(require_role(*ANALYST_ROLES)),
):
    return _render_page(request, "models.html", user)


@router.get("/notes", include_in_schema=False)
async def notes_page(
    request: Request,
    user: CurrentUser = Depends(require_role(*ANALYST_ROLES)),
):
    return _render_page(request, "notes.html", user)


@router.get("/watchlist", include_in_schema=False)
async def watchlist_page(
    request: Request,
    user: CurrentUser = Depends(require_role(*ANALYST_ROLES)),
):
    return _render_page(request, "watchlist.html", user)


@router.get("/admin/user-management", include_in_schema=False)
async def user_management_page(
    request: Request,
    user: CurrentUser = Depends(require_role(RoleName.ADMIN)),
):
    return _render_page(request, "users.html", user)


@router.get("/customer", include_in_schema=False)
async def customer_page(
    request: Request,
    user: CurrentUser = Depends(require_role(RoleName.CUSTOMER)),
):
    return _render_page(request, "customer.html", user)


@router.get("/customer/transactions", include_in_schema=False)
async def customer_transactions_page(
    request: Request,
    user: CurrentUser = Depends(require_role(RoleName.CUSTOMER)),
):
    return _render_page(request, "customer.html", user)
