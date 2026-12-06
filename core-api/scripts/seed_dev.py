"""Dev-only seed: the three roles and one user per role. Passwords come from the environment,
never from the code. Refuses to run unless ENV=dev.

Run from the core-api folder (PowerShell, .venv active, after `alembic upgrade head`):
    $env:SEED_PASSWORD_ADMIN = "..."; $env:SEED_PASSWORD_FRAUD_ANALYST = "..."
    $env:SEED_PASSWORD_CUSTOMER = "..."
    python -m scripts.seed_dev

Safe to run twice: existing roles and users are left alone.
The hash is a standard bcrypt ($2b$) hash, so it verifies with the bcrypt library or passlib.
"""

import asyncio
import os

import bcrypt
from sqlalchemy import select
from pathlib import Path
from dotenv import load_dotenv

from app.config import get_settings
from app.constants import RoleName
from app.db import get_sessionmaker
from app.models import Role, User

load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
ROLE_DESCRIPTIONS = {
    RoleName.ADMIN: "Manages users; sees everything",
    RoleName.FRAUD_ANALYST: "Reviews flagged predictions; keeps notes and the watchlist",
    RoleName.CUSTOMER: "Submits transactions; sees only their own",
}
SEED_EMAILS = {
    RoleName.ADMIN: "admin@fraudmon.dev",
    RoleName.FRAUD_ANALYST: "fraud.analyst@fraudmon.dev",
    RoleName.CUSTOMER: "customer@fraudmon.dev",
}


def _password_for(role: RoleName) -> str:
    var = f"SEED_PASSWORD_{role.name}"
    value = os.environ.get(var)
    if not value:
        raise SystemExit(f"Set {var} before running the seed script.")
    if len(value.encode("utf-8")) > 72:
        raise SystemExit(f"{var} is longer than bcrypt's 72-byte limit.")
    return value


async def main() -> None:
    if get_settings().env != "dev":
        raise SystemExit("seed_dev.py only runs with ENV=dev.")
    passwords = {role: _password_for(role) for role in RoleName}

    async with get_sessionmaker()() as db:
        roles: dict[RoleName, Role] = {}
        for name in RoleName:
            row = await db.scalar(select(Role).where(Role.name == name.value))
            if row is None:
                row = Role(name=name.value, description=ROLE_DESCRIPTIONS[name])
                db.add(row)
            roles[name] = row
        await db.flush()  # assigns ids

        for name in RoleName:
            email = SEED_EMAILS[name]
            if await db.scalar(select(User).where(User.email == email)) is None:
                hashed = bcrypt.hashpw(passwords[name].encode("utf-8"), bcrypt.gensalt())
                db.add(
                    User(
                        email=email,
                        password_hash=hashed.decode("ascii"),
                        role_id=roles[name].id,
                        is_active=True,
                    )
                )
        await db.commit()
    print("Seeded roles and users:", ", ".join(SEED_EMAILS.values()))


if __name__ == "__main__":
    asyncio.run(main())
