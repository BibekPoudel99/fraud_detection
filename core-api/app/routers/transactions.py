"""Customer transaction submission and ownership-protected history."""

import secrets
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.constants import RoleName
from app.db import get_db
from app.deps import CurrentUser, require_role, require_user
from app.models.transaction import Transaction
from app.models.prediction import FraudPrediction

router = APIRouter(prefix="/api/transactions", tags=["transactions"])


class TransactionSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["CASH_IN", "CASH_OUT", "DEBIT", "PAYMENT", "TRANSFER"]
    amount: float = Field(gt=0, allow_inf_nan=False)
    name_dest: str = Field(min_length=1, max_length=64)


class TransactionResponse(BaseModel):
    transaction_id: str
    type: str
    amount: float
    name_dest: str
    source: str
    created_at: datetime
    scoring_status: str
    prediction: None = None


@router.post(
    "",
    response_model=TransactionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def submit_transaction(
    payload: TransactionSubmission,
    user: CurrentUser = Depends(
        require_role(RoleName.ADMIN, RoleName.CUSTOMER)
    ),
    db: AsyncSession = Depends(get_db),
) -> TransactionResponse:
    """Store a customer-submitted transaction without invoking inference."""

    transaction_id = f"customer:{secrets.token_urlsafe(24)}"

    transaction = Transaction(
        transaction_id=transaction_id,
        step=None,
        type=payload.type,
        amount=payload.amount,
        name_orig=None,
        oldbalance_org=None,
        newbalance_orig=None,
        name_dest=payload.name_dest,
        oldbalance_dest=None,
        newbalance_dest=None,
        source="customer_submit",
        owner_user_id=user.id,
    )

    db.add(transaction)
    await db.commit()
    await db.refresh(transaction)

    return TransactionResponse(
        transaction_id=transaction.transaction_id,
        type=transaction.type,
        amount=transaction.amount,
        name_dest=transaction.name_dest,
        source=transaction.source,
        created_at=transaction.created_at,
        scoring_status="NOT_SCORED",
        prediction=None,
    )


@router.get("/mine")
async def list_my_transactions(
    user: CurrentUser = Depends(require_role(RoleName.CUSTOMER)),
    db: AsyncSession = Depends(get_db),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict:
    """Return only transactions owned by the authenticated customer."""

    result = await db.execute(
        select(Transaction)
        .where(Transaction.owner_user_id == user.id)
        .where(Transaction.source == "customer_submit")
        .order_by(Transaction.created_at.desc())
        .limit(limit)
        .offset(offset)
    )

    transactions = result.scalars().all()

    return {
        "items": [
            {
                "transaction_id": item.transaction_id,
                "type": item.type,
                "amount": item.amount,
                "name_dest": item.name_dest,
                "created_at": item.created_at,
                "scoring_status": "NOT_SCORED",
                "prediction": None,
            }
            for item in transactions
        ],
        "limit": limit,
        "offset": offset,
    }
