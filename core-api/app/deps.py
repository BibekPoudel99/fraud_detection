"""Authentication and authorisation dependencies (README 5.12).

Who fills in `request.state.user`?  Member B's session middleware (S1-07), from the Redis
session. Until it exists the user is always None, so every protected route answers 401. That is
the safe default: nothing is open by accident.

`require_role` is here, not in S1-10, so that every router written from now on can use it.
S1-10 adds the ownership helper, the deactivated-user check and the table-driven access test.
"""

from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, status

from app.constants import RoleName


@dataclass(frozen=True)
class CurrentUser:
    id: int
    email: str
    role: str  # a RoleName value


def get_current_user(request: Request) -> CurrentUser | None:
    return getattr(request.state, "user", None)


def require_user(user: CurrentUser | None = Depends(get_current_user)) -> CurrentUser:
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    return user


def require_role(*roles: RoleName) -> Callable[..., CurrentUser]:
    """Dependency factory: 401 without a session, 403 with the wrong role.

    Usage: `@router.get("/x", dependencies=[Depends(require_role(RoleName.ADMIN))])`, or take the
    returned CurrentUser as a parameter: `user: CurrentUser = Depends(require_role(...))`.
    The role comes from the server-side session, never from anything the browser sends.
    """
    if not roles:
        raise ValueError("require_role needs at least one role")
    allowed = {RoleName(r).value for r in roles}

    def dependency(user: CurrentUser = Depends(require_user)) -> CurrentUser:
        if user.role not in allowed:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Forbidden")
        return user

    return dependency
