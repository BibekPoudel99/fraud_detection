"""RBAC-protected placeholder routes for the access-control contract."""

from fastapi import APIRouter, Depends

from app.constants import RoleName
from app.deps import CurrentUser, require_role


router = APIRouter(tags=["role-protected placeholders"])


@router.get("/analyst/predictions")
async def analyst_predictions(
    user: CurrentUser = Depends(
        require_role(RoleName.ADMIN, RoleName.FRAUD_ANALYST)
    ),
):
    """Placeholder for the analyst/admin prediction view."""
    return {"items": []}


@router.get("/customer/transactions")
async def customer_transactions(
    user: CurrentUser = Depends(require_role(RoleName.CUSTOMER)),
):
    """Placeholder for the customer's own transaction view."""
    return {"items": []}
