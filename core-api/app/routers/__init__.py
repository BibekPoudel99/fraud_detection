"""Router registry.

Adding a router: import it below and add ONE line to the list, keeping both in alphabetical
order. If two PRs touch these lines, a merge conflict is expected; keep both lines.
"""

from fastapi import APIRouter

from . import (
    auth,
    batch_uploads,
    casework,
    exports,
    health,
    internal_nepse,
    internal_predictions,
    models_log,
    pages,
    predictions,
    reports,
    reviews,
    transactions,
    users,
)


def all_routers() -> list[APIRouter]:
    return [
        auth.router,
        auth.identity_router,
        batch_uploads.router,
        casework.router,
        exports.router,
        health.router,
        internal_nepse.router,
        internal_predictions.router,
        models_log.router,
        pages.router,
        predictions.router,
        reports.router,
        reviews.router,
        transactions.router,
        users.router,
    ]
