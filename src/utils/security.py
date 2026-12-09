"""Password hashing and JWT access tokens.

Passwords: passlib bcrypt. The raw password is never stored, logged or returned.
Tokens: HS256 JWT with the user id in `sub` and a fixed expiry (settings.JWT_EXPIRE_MINUTES).
"""
import datetime as dt
import hashlib
import secrets
from typing import Optional

import jwt
from passlib.context import CryptContext

from helpers.config import get_settings

# bcrypt only looks at the first 72 bytes of a password, so the API rejects longer ones (see routes/schemes/auth.py).
_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return _pwd_context.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    if not password or not password_hash:
        return False
    try:
        return _pwd_context.verify(password, password_hash)
    except (ValueError, TypeError):
        return False


def generate_refresh_token() -> str:
    """A new opaque refresh token: 256 bits of randomness, not a JWT (it is looked up server side)."""
    return secrets.token_urlsafe(32)


def hash_refresh_token(token: str) -> str:
    """SHA-256 hex of the refresh token, which is what the database stores.

    A fast hash is right here: the token is long and random, so there is nothing to brute force, and the hash
    has to be looked up by value (bcrypt salts each row, so it cannot be searched by index).
    """
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


def create_access_token(user_id: int, email: str, expires_minutes: int = None) -> str:
    settings = get_settings()
    minutes = settings.JWT_EXPIRE_MINUTES if expires_minutes is None else expires_minutes
    now = dt.datetime.now(dt.timezone.utc)
    payload = {
        "sub": str(user_id),
        "email": email,
        "iat": now,
        "exp": now + dt.timedelta(minutes=minutes),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> Optional[dict]:
    """The token payload, or None when the token is invalid or expired."""
    settings = get_settings()
    try:
        return jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError:
        return None
