"""Router registry.

Adding a router: import it below and add ONE line to the list, keeping both in alphabetical
order. If two PRs touch these lines, a merge conflict is expected; keep both lines.
"""

from fastapi import APIRouter

from . import (
    auth,
    batch_uploads,
    health,
    internal_nepse,
    internal_predictions,
    reviews,
    transactions,
)


def all_routers() -> list[APIRouter]:
    return [
        health.router,
        auth.router,
        internal_predictions.router,
        internal_nepse.router,
        transactions.router,
        reviews.router,
        batch_uploads.router,
    ]
