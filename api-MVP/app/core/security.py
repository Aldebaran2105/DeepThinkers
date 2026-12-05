import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from pwdlib import PasswordHash

from app.core.config import settings

password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return password_hash.verify(password, hashed)


def issue_access_token(user_id: UUID, role: str) -> str:
    if len(settings.secret_key) < 32:
        raise RuntimeError("Set SECRET_KEY to at least 32 random characters")
    now = datetime.now(UTC)
    return jwt.encode({
        "sub": str(user_id), "role": role, "type": "access",
        "iat": now, "exp": now + timedelta(minutes=settings.access_token_minutes),
    }, settings.secret_key, algorithm="HS256")


def new_refresh_token() -> tuple[str, str, datetime]:
    raw = secrets.token_urlsafe(48)
    digest = hashlib.sha256(raw.encode()).hexdigest()
    expires = datetime.now(UTC) + timedelta(days=settings.refresh_token_days)
    return raw, digest, expires


def digest_refresh_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def decode_access_token(token: str) -> dict:
    data = jwt.decode(token, settings.secret_key, algorithms=["HS256"])
    if data.get("type") != "access":
        raise jwt.InvalidTokenError("Wrong token type")
    return data
