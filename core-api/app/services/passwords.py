"""Shared bcrypt password hashing and verification."""

import bcrypt


BCRYPT_ROUNDS = 12


def hash_password(password: str) -> str:
    """Hash a UTF-8 password using bcrypt."""
    password_bytes = password.encode("utf-8")

    if len(password_bytes) > 72:
        raise ValueError("Password must not exceed 72 UTF-8 bytes")

    return bcrypt.hashpw(
        password_bytes,
        bcrypt.gensalt(rounds=BCRYPT_ROUNDS),
    ).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    """Safely verify a password against its stored bcrypt hash."""
    password_bytes = password.encode("utf-8")

    if len(password_bytes) > 72:
        return False

    try:
        return bcrypt.checkpw(
            password_bytes,
            password_hash.encode("ascii"),
        )
    except (ValueError, TypeError, UnicodeError):
        return False
