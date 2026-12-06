"""Server-side pagination shared by every list (users, notes, watchlist, prediction log).

One implementation, so the page-size cap is the same everywhere (README 5.14).
`stmt` must select ONE entity, e.g. `select(User).where(...).order_by(User.id)`. Always give it
an ORDER BY, otherwise page contents are not stable.
"""

import math
from dataclasses import dataclass
from typing import Generic, TypeVar

from fastapi import Query
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

T = TypeVar("T")

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100  # server-side cap


@dataclass(frozen=True)
class PageParams:
    page: int = 1
    page_size: int = DEFAULT_PAGE_SIZE

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


def page_params(
    page: int = Query(1, ge=1),
    page_size: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
) -> PageParams:
    """FastAPI dependency: `params: PageParams = Depends(page_params)`."""
    return PageParams(page=page, page_size=page_size)


@dataclass(frozen=True)
class Page(Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int

    @property
    def pages(self) -> int:
        return max(1, math.ceil(self.total / self.page_size))

    @property
    def has_prev(self) -> bool:
        return self.page > 1

    @property
    def has_next(self) -> bool:
        return self.page < self.pages


async def paginate(db: AsyncSession, stmt: Select, params: PageParams) -> Page:
    total = await db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    rows = await db.scalars(stmt.limit(params.page_size).offset(params.offset))
    return Page(
        items=list(rows), total=total or 0, page=params.page, page_size=params.page_size
    )
