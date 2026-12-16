from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import HTTPException, status

from app.constants import RoleName
from app.deps import CurrentUser
from app.models.transaction import Transaction


async def get_owned_transaction(
    db: AsyncSession,
    user: CurrentUser,
    transaction_id: str,
) -> Transaction:
    """Fetch a transaction subject to the caller's role and ownership."""

    statement = select(Transaction).where(
        Transaction.transaction_id == transaction_id
    )

    if user.role == RoleName.CUSTOMER.value:
        statement = statement.where(Transaction.owner_user_id == user.id)
    elif user.role not in {
        RoleName.ADMIN.value,
        RoleName.FRAUD_ANALYST.value,
    }:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden",
        )

    transaction = await db.scalar(statement)

    if transaction is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Transaction not found",
        )

    return transaction
