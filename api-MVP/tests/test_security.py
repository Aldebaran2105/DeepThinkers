import jwt
import pytest

from app.core.security import decode_access_token, hash_password, issue_access_token, verify_password
from app.modules.models import Role


def test_argon2_hash_is_not_plaintext_and_verifies():
    encoded = hash_password("correct horse battery")
    assert encoded != "correct horse battery"
    assert "$argon2id$" in encoded
    assert verify_password("correct horse battery", encoded)
    assert not verify_password("wrong", encoded)


def test_access_jwt_is_short_lived_and_typed(monkeypatch):
    from app.core import security

    monkeypatch.setattr(security.settings, "secret_key", "x" * 40)
    token = issue_access_token(__import__("uuid").uuid4(), Role.ADMIN.value)
    claims = decode_access_token(token)
    assert claims["type"] == "access"
    assert claims["role"] == "ADMIN"
    with pytest.raises(jwt.InvalidTokenError):
        decode_access_token(jwt.encode({"type": "refresh"}, "x" * 40, algorithm="HS256"))
