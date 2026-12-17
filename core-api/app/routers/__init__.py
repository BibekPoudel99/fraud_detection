"""Router registry.

Adding a router: import it below and add ONE line to the list, keeping both in alphabetical
order. If two PRs touch these lines, a merge conflict is expected; keep both lines.
"""

from fastapi import APIRouter

from app import ws

from . import (
    _stubs,
    auth,
    batch_uploads,
    exports,
    health,
    internal_nepse,
    internal_predictions,
    models_log,
    nepse,
    predictions,
    reports,
    reviews,
    transactions,
    users,
)


def all_routers() -> list[APIRouter]:
    return [
        _stubs.router,
        health.router,
        auth.router,
        auth.identity_router,
        internal_predictions.router,
        internal_nepse.router,
        transactions.router,
        reviews.router,
        predictions.router,
        reports.router,
        models_log.router,
        nepse.router,
        batch_uploads.router,
        exports.router,
        users.router,
        ws.router,
    ]
